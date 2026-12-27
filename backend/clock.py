"""Civil time, rate eligibility and closed-gate checks. Intervals are [start, end)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from functools import lru_cache
from zoneinfo import ZoneInfo

class _SnapshotZone(tzinfo):
    """Compatibility only for old host clocks, limited to this snapshot."""
    def __init__(self, zone):
        self.base = zone
        self.final = timezone(zone.utcoffset(datetime(2026, 7, 1)))

    def _source(self, dt):
        return self.final if dt is not None and dt.year >= 2026 and (
            dt.year > 2026 or dt.month >= 7) else self.base

    def utcoffset(self, dt):
        return self._source(dt).utcoffset(dt)

    def dst(self, dt):
        return self._source(dt).dst(dt) or timedelta(0)

    def fromutc(self, dt):
        source = self._source(dt)
        return source.fromutc(dt.replace(tzinfo=source)).replace(tzinfo=self)

    def tzname(self, dt):
        return "America/Vancouver"


def vancouver_zone():
    """Prefer a maintained database, including on Macs with pre-2026 system rules."""
    from importlib.resources import files
    key = "America/Vancouver"
    zone = ZoneInfo(key)
    summer = datetime(2026, 7, 1)
    winter = datetime(2026, 12, 1)
    if zone.utcoffset(winter) != zone.utcoffset(summer):
        try:
            with files("tzdata.zoneinfo.America").joinpath("Vancouver").open("rb") as data:
                zone = ZoneInfo.from_file(data, key)
        except (ModuleNotFoundError, FileNotFoundError):
            pass
        if zone.utcoffset(winter) != zone.utcoffset(summer):
            # The old system database still has the final Vancouver spring
            # transition. Preserve that observed summer offset for this snapshot.
            import warnings
            warnings.warn("Update tzdata for Vancouver. Using the snapshot's final spring offset.")
            return _SnapshotZone(zone)
    return zone


VAN = vancouver_zone()


def local(dt):
    if dt.tzinfo is not None:
        dt = dt.astimezone(VAN)
    return dt.replace(tzinfo=None)


def validate_interval(dt, duration):
    """Reject skipped, repeated or offset-changing civil intervals before billing."""
    end = dt + timedelta(minutes=duration)
    for t in (dt, end):
        first = t.replace(tzinfo=VAN, fold=0)
        second = t.replace(tzinfo=VAN, fold=1)
        if (local(first.astimezone(timezone.utc)) != t
                or first.utcoffset() != second.utcoffset()):
            raise ValueError("Choose a Vancouver time outside the clock change.")
    if dt.replace(tzinfo=VAN).utcoffset() != end.replace(tzinfo=VAN).utcoffset():
        raise ValueError("The stay crosses a clock change. Adjust the arrival or duration.")


def local_now():
    return local(datetime.now(timezone.utc)).replace(second=0, microsecond=0)


@lru_cache(maxsize=512)
def minute(s):
    h, m = map(int, s.split(":"))
    return h * 60 + m


@lru_cache(maxsize=16)
def holidays(year):
    """BC statutory dates. Individual operators can observe different days."""

    def monday(month, n):
        d = date(year, month, 1)
        return d + timedelta(days=(-d.weekday()) % 7 + 7 * (n - 1))

    # Gregorian Easter, Meeus/Jones/Butcher.
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    weekday_offset = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * weekday_offset) // 451
    month, day = divmod(h + weekday_offset - 7 * m + 114, 31)
    friday = date(year, month, day + 1) - timedelta(days=2)
    may = date(year, 5, 24)
    return {
        date(year, 1, 1),
        monday(2, 3),
        friday,
        may - timedelta(days=may.weekday()),
        date(year, 7, 1),
        monday(8, 1),
        monday(9, 1),
        date(year, 9, 30),
        monday(10, 2),
        date(year, 11, 11),
        date(year, 12, 25),
    }


@dataclass(frozen=True)
class Stay:
    arrival: datetime
    duration: int
    event: str = "unknown"
    holiday_override: bool | None = None

    @property
    def day(self):
        return self.arrival.date()

    @property
    def start(self):
        return self.arrival.hour * 60 + self.arrival.minute

    @property
    def end(self):
        return self.start + self.duration

    def date_at(self, d):
        return self.day + timedelta(days=d)

    def holiday(self, d=0):
        day = self.date_at(d)
        if d == 0 and self.holiday_override is not None:
            return self.holiday_override
        return day in holidays(day.year)

    def stamp(self, t):
        delta, m = divmod(t, 1440)
        return f"{m // 60:02d}:{m % 60:02d}" + (" (+1 day)" if delta == 1 else "")


DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


@lru_cache(maxsize=2048)
def matches(days, stay, d=0):
    if days in ("daily", "unspecified", "7 Days a Week", ""):
        return True
    if days == "non-event days":
        return stay.event != "event"
    if days == "holiday":
        return stay.holiday(d)
    if "or holiday" in days and stay.holiday(d):
        return True
    if "except holidays" in days and stay.holiday(d):
        return False
    group = days.split(" ")[0].split("-")
    if any(w not in DAYS for w in group):
        return False
    n = stay.date_at(d).weekday()
    i = DAYS.index(group[0])
    j = DAYS.index(group[-1])
    return (n - i) % 7 <= (j - i) % 7


def valid(r, day):
    date_str = day.isoformat()
    return (not r.get("effective_date") or r["effective_date"] <= date_str) and (
        not r.get("expiration_date") or date_str <= r["expiration_date"]
    )


# These are the unstructured published gate notes in the cleaned snapshot.
# Entries use Vancouver time. Keep the gate separate from the tariff clock.
GATES = {
    "a9118": "daily 06:00 20:00",
    "a220": "Mon-Fri 06:00 23:30",
    "a9119": "daily 06:00 22:00",
    "a9067": "Mon-Fri! 07:30 18:00",
    "a283": "daily 07:00 23:00",
    "a304": "daily 07:00 18:00",
    "a337": "daily 06:00 23:00",
    "a9113": "Mon-Fri 07:00 19:00",
    "a9051": "Mon-Fri! 06:00 22:00,Sat-Sun! 08:00 22:00",
    "a169": "daily 06:00 01:00",
    "a9149": "daily 06:00 00:00",
    "a9173": "Mon-Fri 07:00 19:00",
    "a9105": "Mon-Thu 06:00 22:30,Fri-Sun 06:00 00:00",
    "a9167": "Mon-Fri 07:00 18:00",
    "easy-4": "Mon-Wed 06:00 23:00,Thu-Fri 06:00 01:00,Sat 09:30 01:00,Sun 09:30 23:00",
    "easy-65": "Sun-Thu 07:00 22:00,Fri-Sat 07:00 23:00",
    "easy-1": "daily 06:00 01:00",
    "easy-62": "daily 06:00 23:00",
    "easy-193": "daily 09:00 21:00",
    "i1260": "daily 07:00 23:00",
    "i1733": "daily 08:00 17:00",
    "i1086": "Mon-Fri 06:00 19:00",
    "i1301": "daily 06:00 00:00",
    "i118": "Mon-Fri! 06:00 20:00",
    "i123": "daily 06:00 00:00",
    "i946": "daily 06:00 22:00",
    "i1888": "daily 07:00 23:00",
    "i2377": "daily 06:00 23:00",
    "i1875": "daily 06:00 22:00",
    "i372": "Mon-Fri 05:00 20:00,Sat-Sun 06:00 18:00",
    "i116": "Mon-Fri 06:00 20:00",
    "i2263": "daily 06:00 00:00",
    "i1945": "daily 07:00 00:00",
    "i2212": "daily 06:00 23:00",
    "i1210": "Mon-Fri! 06:00 23:00,Sat! 07:00 23:00,Sun! 07:00 19:00",
    "i952": "Mon-Fri 06:30 23:00,Sat 09:00 23:00,Sun 10:00 23:00",
    "i1338": "Mon-Sat! 10:00 22:00,Sun 11:00 22:00,holiday 11:00 22:00",
    "i1880": "daily 06:00 00:00",
    "precise-800-burrard-street": "Sun-Thu 06:00 23:00,Fri-Sat 06:00 01:00",
    "a9036": "Mon-Fri! 07:00 18:00",
    "i150": "daily 06:00 23:00",
    "i1626": "Mon-Fri 07:00 18:00",
    "i493": "daily 07:00 23:00",
    "i374": "daily 07:00 23:00",
    "i352": "daily 07:00 22:00",
    "i696": "daily 06:00 00:00",
    "precise-commerce-place": "Mon-Fri! 06:00 18:00",
    "precise-park-place": "Mon-Fri! 06:00 23:00,Sat-Sun 08:00 23:00,holiday 08:00 23:00",
    "i2345": "Mon-Fri 17:00 07:00,Sat-Sun 00:00 24:00,holiday 00:00 24:00",
    "i2346": "Mon-Fri 17:00 07:00,Sat-Sun 00:00 24:00,holiday 00:00 24:00",
}


def hours_ok(key, hours, s):
    if key == "i143" and (s.day.weekday() == 6 or s.holiday() or s.end > 1440):
        return False
    if key == "i723" and (s.day.weekday() > 4 or s.end > 1140 or s.holiday()):
        return False
    if key == "i1646" and s.end > 1380:
        return False
    if key in GATES:
        windows = [part.split() for part in GATES[key].split(",")]
    elif (
        hours
        and hours["hours_basis"] == "listed_access"
        and hours["window_type"] != "all_day"
    ):
        windows = [(hours["days"], hours["start_local"], hours["end_local"])]
    else:
        return True
    runs = []
    for days, a, b in windows:
        lo, hi = minute(a), minute(b)
        if hi < lo:
            hi += 1440
        for d in (-1, 0, 1):
            if matches(days.replace("!", " except holidays"), s, d):
                runs.append((d * 1440 + lo, d * 1440 + hi))
    through = s.start
    for lo, hi in sorted(runs):
        if lo <= through < hi:
            through = hi
    return through >= s.end


@lru_cache(maxsize=1)
def offset_table():
    """Let older browser engines use the server's zone rules for local timer labels."""
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    stop = datetime(2028, 1, 3, tzinfo=timezone.utc)
    table = []
    while start <= stop:
        offset = int(start.astimezone(VAN).utcoffset().total_seconds())
        if not table or table[-1][1] != offset:
            table.append((int(start.timestamp()), offset))
        start += timedelta(hours=1)
    return tuple(table)
