import asyncio
from datetime import date, datetime
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from daybreak import app, nanoleaf
from daybreak.engine import Engine
from daybreak.routines import Routine, examples

MONDAY = datetime.fromisoformat("2026-03-02T06:30:00+00:00").timestamp()


@pytest.fixture
def engine(tmp_path):
    e = Engine(tmp_path / "test.db", "UTC")
    yield e
    e.db.close()


def tick(engine, *times):
    for seconds in times:
        asyncio.run(engine.tick(MONDAY + seconds))


def runs(engine):
    return [dict(row) for row in engine.db.execute("SELECT * FROM runs ORDER BY id")]


def test_schedule_and_completion(engine):
    tick(engine, -1)
    assert not runs(engine)
    tick(engine, 0, 972)
    assert engine.device(1)["brightness"] == 37
    tick(engine, 1802, 1804)
    assert engine.device(1)["brightness"] == 80
    assert [r["status"] for r in runs(engine)] == ["Success"]


def test_midnight_and_dst():
    r = examples()[0]
    r.finish = "00:15"
    start, end = r.due(MONDAY - 7 * 3600 + 900, ZoneInfo("UTC"))
    assert end - start == 1800
    assert start == MONDAY - 6 * 3600 - 45 * 60
    assert not r.due(MONDAY - 7 * 3600 + 900 - 86400, ZoneInfo("UTC"))
    r.days = [6]
    r.finish = "02:15"
    london = ZoneInfo("Europe/London")
    start, end = r.occurrence(date(2026, 3, 29), london)
    assert datetime.fromtimestamp(start, london).hour == 0
    assert end - start == 1800


@pytest.mark.parametrize(
    "bad",
    [
        {"days": []},
        {"once": "2099-01-01"},
        {"finish": "27:99"},
        {"maximum": 110},
        {"duration": 0},
        {"frames": [{"at": 0, "colour": "#abcabc", "level": 25}] * 2},
    ],
)
def test_bad_routines(bad):
    with pytest.raises(ValidationError):
        Routine.model_validate({**examples()[0].model_dump(), **bad})


def test_one_off_and_recovery(engine, tmp_path):
    r = examples()[0]
    r.days = []
    r.once = date(2026, 3, 2)
    engine.save(r, 1)
    tick(engine, 2)
    assert not engine.routines()[1].enabled
    engine.db.close()
    restarted = Engine(tmp_path / "test.db", "UTC")
    tick(restarted, 4, 86402)
    assert [r["status"] for r in runs(restarted)] == ["Interrupted"]
    restarted.db.close()


def test_skip_pause_and_conflict(engine):
    r = examples()[0]
    r.skip = True
    engine.save(r, 1)
    tick(engine, 1, 3)
    assert not engine.routines()[1].skip
    assert runs(engine)[0]["detail"] == "Skip next"
    engine.paused = MONDAY + 86430
    tick(engine, 86400, 86440)
    assert runs(engine)[1]["detail"] == "Schedules paused"
    engine.save(examples()[0])
    tick(engine, 172800, 172801)
    assert len(engine.active) == 1
    assert runs(engine)[-1]["detail"] == "Another routine is running"
    engine.stop(1, "Manual override")
    tick(engine, 172812)
    assert not engine.active
    assert runs(engine)[2]["status"] == "Interrupted"


def test_independent_controllers_and_failure(engine, monkeypatch):
    engine.db.execute("INSERT INTO devices(name,address) VALUES('Light','10.0.0.1')")
    r = examples()[0]
    r.device = 2
    engine.save(r)
    apply = AsyncMock(side_effect=nanoleaf.ControllerError("Offline"))
    monkeypatch.setattr(nanoleaf, "apply", apply)
    tick(engine, 1, 2)
    assert [r["status"] for r in runs(engine)] == ["Running", "Failed"]
    assert not engine.device(2)["connected"]
    apply.assert_awaited_once()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DAYBREAK_DATA", str(tmp_path))
    monkeypatch.delenv("SYSLOG_HOST", raising=False)
    monkeypatch.setattr(app, "password", None)
    with TestClient(app.app, headers={"X-Daybreak": "1"}) as c:
        yield c


def test_api(client):
    data = client.get("/api/state").json()["routines"][0]
    data.pop("id")
    data["name"] = "Changed"
    key = client.post("/api/routines", json=data).json()["id"]
    path = f"/api/routines/{key}"
    assert client.put(path, json={**data, "days": []}).status_code == 422
    assert client.patch(path, json={"skip": True}).is_success
    assert client.get("/api/state").json()["routines"][-1]["skip"]
    assert client.delete(path).is_success
    assert client.delete(path).status_code == 404
    assert client.put("/api/settings", json={"zone": "Mars"}).status_code == 422
    assert client.put(
        "/api/settings", json={"zone": "Europe/London", "pause_minutes": 1}
    ).is_success
    state = client.get("/api/state").json()
    assert state["paused"] and state["zone"] == "Europe/London"


def test_pair_and_control(client, monkeypatch):
    calls = []

    async def transport(self, method, url, json=None):
        calls.append((method, url, json))
        data = {
            "POST": {"auth_token": "private-token"},
            "GET": {"state": {"on": {"value": True}}},
            "PUT": None,
        }
        return httpx.Response(
            200, request=httpx.Request(method, url), json=data[method]
        )

    monkeypatch.setattr(httpx.AsyncClient, "request", transport)
    for address in ["invalid", "127.0.0.1", "169.254.169.254", "8.8.8.8"]:
        assert (
            client.post(
                "/api/devices", json={"name": "Bedroom", "address": address}
            ).status_code
            == 422
        )
    key = client.post(
        "/api/devices", json={"name": "Bedroom", "address": "192.168.1.40"}
    ).json()["id"]
    assert "private-token" not in client.get("/api/state").text
    path = f"/api/devices/{key}"
    assert client.post(path + "/test").json()["power"]
    assert client.put(
        path + "/light", json={"colour": "#00ff00", "brightness": 55}
    ).is_success
    assert calls[0] == ("POST", "http://192.168.1.40:16021/api/v1/new", None)
    assert calls[-1][1].endswith("/private-token/state")
    assert calls[-1][2]["hue"]["value"] == 120
    assert calls[-1][2]["brightness"]["value"] == 55
    assert client.put(
        path + "/light", json={"colour": "#00ff00", "brightness": 0}
    ).is_success
    assert calls[-1][2] == {"on": {"value": False}}
    assert client.delete(path).is_success


def test_authentication(client, monkeypatch):
    client.headers.pop("x-daybreak")
    assert client.post("/api/discover").status_code == 403
    monkeypatch.setattr(app, "password", "test")
    assert client.get("/health").is_success
    assert client.get("/api/state").status_code == 401
    assert client.get("/api/state", auth=("daybreak", "test")).is_success


def test_snapshot_round_trip(engine, tmp_path):
    from daybreak.backup import copy_database

    tick(engine, 1, 1800)
    copy_database(tmp_path / "test.db", tmp_path / "backup.db")
    copy_database(tmp_path / "backup.db", tmp_path / "recovered.db")
    recovered = Engine(tmp_path / "recovered.db", "UTC")
    assert runs(recovered) == runs(engine)
    assert recovered.routines() == engine.routines()
    assert recovered.device(1)["brightness"] == 80
    recovered.db.close()
