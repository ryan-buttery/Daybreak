import colorsys
import ipaddress
import re
import socket
import time

import httpx

NETWORKS = [
    ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
]


def local(address):
    return any(ipaddress.IPv4Address(address) in net for net in NETWORKS)


class ControllerError(Exception):
    pass


async def request(address, method, path, body=None):
    if not local(address):
        raise ControllerError("Use the private IPv4 address of your panels.")
    try:
        # Never pass local controller tokens to a configured HTTP proxy.
        async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
            response = await client.request(
                method, f"http://{address}:16021/api/v1/{path}", json=body
            )
            if response.status_code in (401, 403):
                raise ControllerError(
                    "Pairing denied. Hold the power button until the LED flashes and try again."
                )
            response.raise_for_status()
            if response.content:
                return response.json()
    except (ValueError, httpx.HTTPError):
        raise ControllerError(
            "No valid response from the panels. Check power, address and local network."
        ) from None


async def pair(address):
    data = await request(address, "POST", "new")
    token = data.get("auth_token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not re.fullmatch("[a-zA-Z0-9_-]{1,128}", token):
        raise ControllerError("The controller did not return a pairing token.")
    return token


async def test(device):
    data = await request(device["address"], "GET", device["token"])
    if not isinstance(data, dict) or not isinstance(data.get("state"), dict):
        raise ControllerError("Unexpected controller response.")
    state = data["state"]
    return {
        "model": data.get("model", "Nanoleaf"),
        "firmware": data.get("firmwareVersion", ""),
        "capabilities": [
            key for key in ("on", "brightness", "hue", "sat", "ct") if key in state
        ],
        "power": state.get("on", {}).get("value"),
        "brightness": state.get("brightness", {}).get("value"),
    }


async def apply(device, colour, brightness):
    payload = {"on": {"value": brightness > 0}}
    if brightness:
        rgb = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        hue, sat, _value = colorsys.rgb_to_hsv(*rgb)
        payload.update(
            hue={"value": round(hue * 360) % 360},
            sat={"value": round(sat * 100)},
            brightness={"value": brightness, "duration": 0},
        )
    await request(device["address"], "PUT", device["token"] + "/state", payload)


def discover():
    message = (
        "M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n"
        'MAN: "ssdp:discover"\r\nMX: 2\r\nST: nanoleaf_aurora:light\r\n\r\n'
    )
    found = set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.sendto(message.encode(), ("239.255.255.250", 1900))
        end = time.monotonic() + 2.5
        while time.monotonic() < end:
            sock.settimeout(max(0.01, end - time.monotonic()))
            try:
                reply, (address, _) = sock.recvfrom(4096)
            except TimeoutError:
                break
            if b"nanoleaf" in reply.lower() and local(address):
                found.add(address)
    return sorted(found)
