# Daybreak

Schedule local Nanoleaf Light Panels from your phone or browser. A single container runs FastAPI, APScheduler and the web interface. SQLite holds the settings, routines, controller credentials and history in one Docker volume. The browser can close while the scheduler runs.

![Daybreak routine editor with a simulated sunrise](docs/desktop.png)

[Phone routine list](docs/mobile.png) · [Phone editor](docs/editor.png)

## First start

Install Docker with the Compose plugin. From this directory, run the following commands.

```sh
cp .env.example .env
docker compose up --build -d
```

Open [Daybreak](http://127.0.0.1:3000) on the host. Go to **Settings** and choose your household time zone before scheduling any lights. The initial setting comes from `TZ` and defaults to UTC. The database remembers subsequent changes.

Three sample routines target the built-in demo device. Try playing a sunrise or dragging its timeline. These previews only affect the screen. To test the full scheduler, set a one-minute demo routine to finish two minutes from now and check **History**.

### Phone access

Compose binds to loopback by default. For household access, put the app behind an HTTPS reverse proxy on your home server. Route the entire origin to port 3000, including the API. Set `DAYBREAK_PASSWORD` in your private `.env` and run `docker compose up -d` again. The username is `daybreak`. Anyone with access can control the lights and change every schedule. Basic authentication requires HTTPS to protect credentials in transit. Keep the service off the public internet.

If needed, set `BIND_ADDRESS` to a specific private interface and restrict inbound access to the trusted proxy. Use `PORT` to change the host port. In Android Chrome, open the trusted HTTPS URL, then choose **Add to Home screen** or **Install app**. Live control needs connectivity to the server.

### Connect a Nanoleaf Aurora

1. Put the host on a network that can reach the controller on TCP 16021. A DHCP reservation keeps its address stable.
2. Open **Devices → Add device → Find devices**. If SSDP multicast is blocked by Docker, Wi-Fi isolation or a VLAN, type the controller's private IPv4 address. Supported address ranges are 10/8, 172.16/12 and 192.168/16.
3. Hold the controller power button for about 5–7 seconds until the LED flashes. Select **Pair device** within 30 seconds.
4. Choose **Test** to read the model, firmware, power state and supported controls. The connection dot reflects the last successful or failed operation. Select **Control** for a live colour and brightness test.
5. Edit a routine, choose the new device and save. Existing demo routines stay on the demo device until reassigned. Saving or enabling a routine during its scheduled window may start it immediately.

The controller uses the local Nanoleaf HTTP API. The pairing token stays in the server database. Protect your home network, data volume and backups. **Forget controller** removes Daybreak's local record after you reassign its routines. It does not revoke the token on the panels.

## Routines

- **Finish time** sets the end of the effect in the household time zone. A 30-minute routine ending at 07:00 starts at 06:30. Select weekly days or a single date. The selected day is always the finish day. Durations range from 1 to 720 minutes.
- **Edit transition** lets you add up to 20 points including both endpoints. Select a point to change its colour, position or brightness. Each level is a percentage of maximum brightness. A level of 50% with an 80% maximum gives 40% output. Set a level of 0% to switch off. The simulator illustrates the colour progression across panels. The physical controller receives one hue, saturation and brightness for the whole array every two seconds.
- **Duplicate** opens an unsaved copy. Switch it on after saving. Use **…** to skip the next occurrence, undo the skip or delete a routine.
- **Pause all routines** suspends scheduling for a chosen interval. Resume early using the banner. Pausing, disabling or editing a running routine stops it at its current light level. **Control** can stop a run or override it directly. Physical button presses and other apps cannot be detected reliably and may be overwritten by the next frame.
- **History** lists the 200 most recent runs. The first run on a controller keeps control. Simultaneous starts on that controller use creation order, with later runs recorded as skipped. Different devices run independently. A failed controller request ends the run and records the error.
- A one-off disables itself when claimed. Restarting marks incomplete runs interrupted. An occurrence already recorded will not be replayed. A previously unseen schedule still in its window joins at the current position. Fully missed recurring windows are not replayed or logged. A missed one-off is logged as skipped.
- Daylight-saving changes use elapsed duration. Repeated finish times use the first occurrence. A finish time in a spring-forward gap moves ahead by the size of the gap.

## Operations

Keep one application process and one container per volume. To read logs, run `docker compose logs -f daybreak`. Set `SYSLOG_HOST` and optional `SYSLOG_PORT` (UDP 514 by default) for run events. Health checks use `GET /health`. The JSON API schema is available at `/openapi.json`. Include the header `X-Daybreak: 1` for all writes. A read example is `curl http://127.0.0.1:3000/api/state`. Add `-u daybreak` if authentication is enabled.

### Back up and restore

Run a consistent online backup from a private directory. The snapshot contains controller tokens. Keep it out of version control.

```sh
umask 077
docker compose exec -T daybreak python -m daybreak.backup > daybreak-backup.db
```

Restoring replaces the current database. First back it up under a different name. Stop the service and restore from a trusted snapshot.

```sh
docker compose stop daybreak
docker compose run --rm --no-deps -T daybreak python -m daybreak.backup --restore < daybreak-backup.db
docker compose up -d
```

The restore checks SQLite integrity and expected tables. Back up `.env` separately. Normal Compose restarts retain the volume. Deleting the volume removes all saved data.

## Development

Use Python 3.12. All frontend assets are bundled and require no Node build.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn daybreak.app:app --port 3000
```

Local runs read environment variables from the shell and store data under `data/` unless `DAYBREAK_DATA` is set. Run checks in the same environment.

```sh
python -m pip install pytest playwright
python -m playwright install chromium
python -m pytest -q
python tests/browser.py
```

The browser test starts an isolated server and uses a temporary database. Controller tests mock Nanoleaf requests. Real hardware discovery, pairing, panel colour and Android installation need a local check.

## Licence

See [LICENSE](LICENSE). The bundled [DM Sans](daybreak/static/DM-Sans-LICENSE.txt) and [Lucide](daybreak/static/Lucide-LICENSE.txt) assets retain their respective licences.
