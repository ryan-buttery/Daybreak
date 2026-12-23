import asyncio
import logging
import sqlite3
import time
from zoneinfo import ZoneInfo

from . import nanoleaf
from .routines import Routine, examples

log = logging.getLogger("daybreak")


class Engine:
    """One event loop owns SQLite and the per-device output locks."""

    def __init__(self, path, zone):
        self.db = db = sqlite3.connect(path, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS devices(
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, address TEXT UNIQUE, token TEXT,
            colour TEXT DEFAULT '#ff9d51', brightness INTEGER DEFAULT 50, connected INTEGER);
        CREATE TABLE IF NOT EXISTS routines(id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT);
        CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, zone TEXT, paused REAL);
        CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, routine INTEGER, name TEXT, device INTEGER,
            started REAL, finish REAL, status TEXT, detail TEXT, UNIQUE(routine,finish));
        """)
        if not db.execute("SELECT 1 FROM settings").fetchone():
            with db:
                db.execute("BEGIN")
                db.execute("INSERT INTO settings VALUES(1,?,0)", (zone,))
                db.execute(
                    "INSERT INTO devices(name,connected) VALUES('Demo device',1)"
                )
                for r in examples():
                    self.save(r)
        settings = db.execute("SELECT * FROM settings").fetchone()
        self.zone = ZoneInfo(settings["zone"])
        self.paused = settings["paused"]
        self.active = {}
        self.locks = {}
        db.execute(
            "UPDATE runs SET status='Interrupted',detail='Service restarted' WHERE status='Running'"
        )

    def device(self, key):
        row = self.db.execute("SELECT * FROM devices WHERE id=?", (key,)).fetchone()
        if not row:
            raise KeyError("Device not found")
        return row

    def routines(self):
        return {
            key: Routine.model_validate_json(data)
            for key, data in self.db.execute("SELECT id,data FROM routines ORDER BY id")
        }

    def save(self, r, key=None):
        self.device(r.device)
        if key is None:
            return self.db.execute(
                "INSERT INTO routines(data) VALUES(?)", (r.model_dump_json(),)
            ).lastrowid
        if not self.db.execute(
            "UPDATE routines SET data=? WHERE id=?", (r.model_dump_json(), key)
        ).rowcount:
            raise KeyError("Routine not found")
        return key

    def lock(self, key):
        return self.locks.setdefault(key, asyncio.Lock())

    async def output(self, key, colour, brightness):
        device = self.device(key)
        try:
            if device["address"]:
                await nanoleaf.apply(device, colour, brightness)
        except nanoleaf.ControllerError:
            self.db.execute("UPDATE devices SET connected=0 WHERE id=?", (key,))
            raise
        self.db.execute(
            "UPDATE devices SET colour=?,brightness=?,connected=1 WHERE id=?",
            (colour, brightness, key),
        )

    def stop(self, key, detail, status="Interrupted"):
        if key in self.active:
            run, _routine, _start, _finish = self.active.pop(key)
            self.db.execute(
                "UPDATE runs SET status=?,detail=? WHERE id=?", (status, detail, run)
            )
            log.info("run=%s device=%s %s %s", run, key, status, detail)

    async def write_frame(self, key, entry, now):
        async with self.lock(key):
            if self.active.get(key) != entry:
                return
            _run, r, start, finish = entry
            colour, brightness = r.sample(100 * (now - start) / (finish - start))
            try:
                await self.output(key, colour, brightness)
            except nanoleaf.ControllerError as exc:
                self.stop(key, str(exc), "Failed")
                return
            if now >= finish:
                self.stop(key, "Transition complete", "Success")

    async def tick(self, now=None):
        now = time.time() if now is None else now
        # Finish outgoing routines before claiming any back-to-back slots.
        await asyncio.gather(
            *(
                self.write_frame(key, item, now)
                for key, item in list(self.active.items())
                if item[3] <= now
            )
        )
        for key, r in self.routines().items():
            if not r.enabled:
                continue
            due = r.due(now, self.zone)
            if not due:
                if r.once and r.occurrence(r.once, self.zone)[1] <= now:
                    self.db.execute(
                        """INSERT OR IGNORE INTO runs(routine,name,device,started,finish,status,detail)
                       VALUES(?,?,?,?,?,'Skipped','Missed one-off')""",
                        (
                            key,
                            r.name,
                            r.device,
                            now,
                            r.occurrence(r.once, self.zone)[1],
                        ),
                    )
                    self.save(
                        r.model_copy(update={"enabled": False, "skip": False}), key
                    )
                continue
            start, finish = due
            reason = (
                "Skip next"
                if r.skip
                else "Schedules paused"
                if now < self.paused
                else "Another routine is running"
                if r.device in self.active
                else ""
            )
            with self.db:
                self.db.execute("BEGIN")
                cursor = self.db.execute(
                    """INSERT OR IGNORE INTO runs(routine,name,device,started,finish,status,detail)
                    VALUES(?,?,?,?,?,?,?)""",
                    (
                        key,
                        r.name,
                        r.device,
                        now,
                        finish,
                        "Skipped" if reason else "Running",
                        reason,
                    ),
                )
                if not cursor.rowcount:
                    continue
                if r.once or r.skip:
                    self.save(
                        r.model_copy(update={"enabled": not r.once, "skip": False}), key
                    )
            log.info("routine=%s device=%s %s", key, r.device, reason or "Started")
            if not reason:
                self.active[r.device] = (cursor.lastrowid, r, start, finish)
        await asyncio.gather(
            *(
                self.write_frame(key, item, now)
                for key, item in list(self.active.items())
            )
        )
