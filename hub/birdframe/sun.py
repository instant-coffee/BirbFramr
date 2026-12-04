"""Sunrise and sunset, using the NOAA solar position equations. Accurate to a minute or two, which is plenty."""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone


def _sun_times_utc(day: date, lat: float, lon: float) -> tuple[datetime | None, datetime | None]:
    """Return (sunrise, sunset) in UTC for the given calendar day. None during polar day or night."""
    n = day.timetuple().tm_yday
    gamma = 2 * math.pi / 365 * (n - 1)
    eqtime = 229.18 * (
        0.000075 + 0.001868 * math.cos(gamma) - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma) - 0.040849 * math.sin(2 * gamma)
    )
    decl = (
        0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma) + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma) + 0.00148 * math.sin(3 * gamma)
    )
    lat_r = math.radians(lat)
    zenith = math.radians(90.833)
    cos_ha = math.cos(zenith) / (math.cos(lat_r) * math.cos(decl)) - math.tan(lat_r) * math.tan(decl)
    if cos_ha > 1 or cos_ha < -1:
        return None, None
    ha = math.degrees(math.acos(cos_ha))
    midnight = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    rise_min = 720 - 4 * (lon + ha) - eqtime
    set_min = 720 - 4 * (lon - ha) - eqtime
    return midnight + timedelta(minutes=rise_min), midnight + timedelta(minutes=set_min)


def sun_times(local_day: date, lat: float, lon: float, tz) -> tuple[datetime, datetime]:
    rise, sset = _sun_times_utc(local_day, lat, lon)
    if rise is None or sset is None:
        raise ValueError("No sunrise or sunset on this day at this latitude")
    return rise.astimezone(tz), sset.astimezone(tz)


def is_night(now: datetime, lat: float, lon: float, margin_minutes: int = 30) -> bool:
    """True from sunset + margin until sunrise - margin. `now` must be timezone-aware."""
    rise, sset = sun_times(now.date(), lat, lon, now.tzinfo)
    margin = timedelta(minutes=margin_minutes)
    return now < rise - margin or now > sset + margin


def next_morning(now: datetime, lat: float, lon: float, margin_minutes: int = 30) -> datetime:
    """When night ends (sunrise - margin), today or tomorrow."""
    margin = timedelta(minutes=margin_minutes)
    rise, _ = sun_times(now.date(), lat, lon, now.tzinfo)
    if now < rise - margin:
        return rise - margin
    rise, _ = sun_times(now.date() + timedelta(days=1), lat, lon, now.tzinfo)
    return rise - margin
