import asyncio
import base64
import ipaddress
import logging
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from logging.handlers import SysLogHandler
from pathlib import Path
from zoneinfo import ZoneInfo, available_timezones

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field

from . import nanoleaf
from .engine import Engine, log
from .routines import Colour, Input, Name, Percent, Routine, examples


@asynccontextmanager
async def lifespan(app):
    logging.getLogger("httpx").setLevel(logging.WARNING)
    log.setLevel(logging.INFO)
    log.handlers = [logging.StreamHandler()]
    if host := os.getenv("SYSLOG_HOST"):
        handler = SysLogHandler(address=(host, int(os.getenv("SYSLOG_PORT", "514"))))
        handler.setFormatter(logging.Formatter("daybreak %(levelname)s %(message)s"))
        log.addHandler(handler)
    directory = Path(os.getenv("DAYBREAK_DATA", "data"))
    directory.mkdir(exist_ok=True, parents=True, mode=0o700)
    global engine
    engine = Engine(directory / "daybreak.db", os.getenv("TZ", "UTC"))
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        engine.tick, "interval", seconds=2, coalesce=True, max_instances=1
    )
    scheduler.start()
    try:
        yield
    finally:
        scheduler.shutdown()
        await asyncio.sleep(0)
        engine.db.close()


app = FastAPI(title="Daybreak", lifespan=lifespan, docs_url=None, redoc_url=None)
password = os.getenv("DAYBREAK_PASSWORD")


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.url.path != "/health" and password:
        expected = b"Basic " + base64.b64encode(f"daybreak:{password}".encode())
        if not secrets.compare_digest(
            request.headers.get("authorization", "").encode(), expected
        ):
            return Response(
                status_code=401, headers={"WWW-Authenticate": 'Basic realm="Daybreak"'}
            )
    if (
        request.method not in ("GET", "HEAD")
        and request.headers.get("x-daybreak") != "1"
    ):
        return Response(status_code=403)
    result = await call_next(request)
    result.headers["X-Content-Type-Options"] = "nosniff"
    result.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'; base-uri 'none'"
    )
    result.headers["Cache-Control"] = (
        "no-store" if request.url.path.startswith("/api") else "no-cache"
    )
    return result


@app.exception_handler(KeyError)
async def missing(request, err):
    return JSONResponse({"detail": err.args[0]}, 404)


@app.exception_handler(nanoleaf.ControllerError)
async def unreachable(request, err):
    return JSONResponse({"detail": str(err)}, 502)


@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/api/state")
async def state():
    devices = [
        dict(row)
        for row in engine.db.execute(
            "SELECT id,name,address,colour,brightness,connected FROM devices"
        )
    ]
    for device in devices:
        active = engine.active.get(device["id"])
        device["running"] = active[1].name if active else None
    return {
        "devices": devices,
        "zone": str(engine.zone),
        "paused": engine.paused if engine.paused > time.time() else 0,
        "routines": [
            dict(id=k, **r.model_dump()) for k, r in engine.routines().items()
        ],
        "presets": examples(),
    }


@app.get("/api/history")
async def history():
    return [
        dict(row)
        for row in engine.db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 200")
    ]


@app.post("/api/routines")
async def create(r: Routine):
    return {"id": engine.save(r)}


async def interrupt(key):
    for device, entry in list(engine.active.items()):
        row = engine.db.execute(
            "SELECT routine FROM runs WHERE id=?", (entry[0],)
        ).fetchone()
        if row[0] == key:
            async with engine.lock(device):
                if entry == engine.active.get(device):
                    engine.stop(device, "Routine changed")


@app.put("/api/routines/{key}")
async def replace(key: int, r: Routine):
    engine.save(r, key)
    await interrupt(key)
    return {"id": key}


@app.delete("/api/routines/{key}")
async def delete(key: int):
    if not engine.db.execute("DELETE FROM routines WHERE id=?", (key,)).rowcount:
        raise KeyError("Routine not found")
    await interrupt(key)


class Patch(Input):
    enabled: bool | None = None
    skip: bool | None = None


@app.patch("/api/routines/{key}")
async def toggle(key: int, patch: Patch):
    r = engine.routines().get(key)
    if not r:
        raise KeyError("Routine not found")
    r = r.model_copy(update=patch.model_dump(exclude_none=True))
    engine.save(r, key)
    if not r.enabled:
        await interrupt(key)


class Settings(Input):
    zone: str | None = None
    pause_minutes: int | None = Field(default=None, ge=0, le=525600)


@app.get("/api/zones")
async def zones():
    return sorted(available_timezones())


@app.put("/api/settings")
async def settings(data: Settings):
    if data.zone is not None:
        if data.zone not in available_timezones():
            raise HTTPException(422, "Unknown time zone")
        engine.zone = ZoneInfo(data.zone)
    if data.pause_minutes is not None:
        engine.paused = (
            time.time() + data.pause_minutes * 60 if data.pause_minutes else 0
        )
    engine.db.execute(
        "UPDATE settings SET zone=?,paused=?", (str(engine.zone), engine.paused)
    )
    if data.pause_minutes:
        for device in list(engine.active):
            async with engine.lock(device):
                engine.stop(device, "Schedules paused")


class Light(Input):
    colour: Colour
    brightness: Percent


@app.put("/api/devices/{key}/light")
async def control(key: int, light: Light):
    async with engine.lock(key):
        engine.stop(key, "Manual override")
        await engine.output(key, light.colour, light.brightness)


@app.post("/api/devices/{key}/stop")
async def stop(key: int):
    async with engine.lock(key):
        engine.stop(key, "Stopped manually")


@app.post("/api/devices/{key}/test")
async def test_device(key: int):
    device = engine.device(key)
    if not device["address"]:
        return {
            "model": "Demo device",
            "capabilities": ["on", "brightness", "hue", "sat"],
            "power": bool(device["brightness"]),
            "brightness": device["brightness"],
        }
    try:
        result = await nanoleaf.test(device)
    except nanoleaf.ControllerError:
        engine.db.execute("UPDATE devices SET connected=0 WHERE id=?", (key,))
        raise
    engine.db.execute("UPDATE devices SET connected=1 WHERE id=?", (key,))
    return result


@app.post("/api/discover")
async def discover():
    try:
        return await asyncio.to_thread(nanoleaf.discover)
    except OSError:
        raise HTTPException(
            503, "Discovery unavailable. Enter the controller address manually."
        )


class Device(Input):
    name: Name
    address: ipaddress.IPv4Address


@app.post("/api/devices")
async def add(device: Device):
    address = str(device.address)
    if not nanoleaf.local(address):
        raise HTTPException(422, "Enter a private IPv4 address.")
    if engine.db.execute(
        "SELECT id FROM devices WHERE address=?", (address,)
    ).fetchone():
        raise HTTPException(409, "This controller is already paired.")
    token = await nanoleaf.pair(address)
    try:
        cursor = engine.db.execute(
            "INSERT INTO devices(name,address,token,connected) VALUES(?,?,?,1)",
            (device.name, address, token),
        )
    except sqlite3.IntegrityError:
        raise HTTPException(409, "This controller is already paired.")
    return {"id": cursor.lastrowid}


@app.delete("/api/devices/{key}")
async def remove(key: int):
    if (
        key == 1
        or key in engine.active
        or any(r.device == key for r in engine.routines().values())
    ):
        raise HTTPException(
            409,
            "Keep the demo device and reassign routines before removing a controller.",
        )
    engine.device(key)
    engine.db.execute("DELETE FROM devices WHERE id=?", (key,))


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
