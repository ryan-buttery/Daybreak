from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Percent = Annotated[int, Field(ge=0, le=100)]
Colour = Annotated[str, Field(pattern=r"^#[a-fA-F0-9]{6}$")]
Name = Annotated[str, Field(min_length=1, max_length=60)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Frame(Input):
    at: Percent
    colour: Colour
    level: Percent


class Routine(Input):
    name: Name
    kind: Literal["Sunrise", "Sunset", "Night light", "Custom"]
    finish: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    duration: int = Field(ge=1, le=720)
    maximum: int = Field(ge=1, le=100)
    days: list[Annotated[int, Field(ge=0, le=6)]] = Field(max_length=7)
    once: date | None = None
    enabled: bool = True
    skip: bool = False
    frames: list[Frame] = Field(min_length=2, max_length=20)
    device: int = 1

    @model_validator(mode="after")
    def validate_timeline(self):
        points = [f.at for f in self.frames]
        if points[0] != 0 or points[-1] != 100 or points != sorted(set(points)):
            raise ValueError("Use distinct, increasing keyframes from 0 to 100%.")
        if bool(self.once) == bool(self.days) or len(self.days) != len(set(self.days)):
            raise ValueError("Choose a single date or at least one weekday.")
        return self

    def sample(self, position):
        t = max(0, min(100, position))
        for a, b in zip(self.frames, self.frames[1:]):
            if t <= b.at:
                weight = (t - a.at) / (b.at - a.at)

                def mix(start, end, weight=weight):
                    return start + (end - start) * weight

                rgb = [
                    int(
                        mix(int(a.colour[i : i + 2], 16), int(b.colour[i : i + 2], 16))
                        + 0.5
                    )
                    for i in (1, 3, 5)
                ]
                return "#{:02x}{:02x}{:02x}".format(*tuple(rgb)), int(
                    mix(a.level, b.level) * self.maximum / 100 + 0.5
                )

    def occurrence(self, day, zone):
        # Resolve the finish in wall time. Use elapsed seconds across DST boundaries.
        if self.once != day and day.weekday() not in self.days:
            return None
        dt = datetime.fromisoformat(f"{day}T{self.finish}").replace(tzinfo=zone)
        finish = dt.timestamp()
        return finish - self.duration * 60, finish

    def due(self, now, zone):
        today = datetime.fromtimestamp(now, zone).date()
        for day in (today, today + timedelta(days=1)):
            occurrence = self.occurrence(day, zone)
            if occurrence and occurrence[0] <= now < occurrence[1]:
                return occurrence


def examples():
    warm = [
        (0, "#912426", 1),
        (35, "#eb5229", 24),
        (70, "#ff994a", 65),
        (100, "#ffe2a1", 100),
    ]
    return [
        Routine(
            name=name,
            kind=kind,
            finish=finish,
            duration=duration,
            maximum=maximum,
            days=list(range(days)),
            enabled=enabled,
            frames=[
                Frame(at=at, colour=colour, level=level) for at, colour, level in frames
            ],
        )
        for name, kind, finish, duration, maximum, days, enabled, frames in [
            ("Morning sunrise", "Sunrise", "07:00", 30, 80, 5, True, warm),
            (
                "Evening wind-down",
                "Sunset",
                "22:30",
                45,
                65,
                7,
                True,
                [
                    (0, "#ffc980", 100),
                    (35, "#ff8864", 65),
                    (70, "#d75672", 25),
                    (100, "#713664", 0),
                ],
            ),
            (
                "Night light",
                "Night light",
                "02:00",
                5,
                5,
                7,
                False,
                [(0, "#585598", 30), (100, "#b49bec", 100)],
            ),
        ]
    ]
