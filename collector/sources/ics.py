"""iCal (.ics) takvim akislari: dernek / fuar / dogaseverler takvimleri. Tekrarlayan (RRULE) etkinlikler acilir."""
from __future__ import annotations

import datetime as dt
import logging
from typing import Any, Dict, List, Optional

import icalendar
import recurring_ical_events

from ..classify import classify
from ..model import Event
from ..util import session

log = logging.getLogger("ics")


def _txt(v: Any) -> str:
    return str(v) if v is not None else ""


def parse_ics(data: bytes, src: Dict[str, Any], today: dt.date, horizon_days: int) -> List[Event]:
    cal = icalendar.Calendar.from_ical(data)
    window_end = today + dt.timedelta(days=horizon_days)
    out: List[Event] = []
    for comp in recurring_ical_events.of(cal).between(today, window_end):
        title = _txt(comp.get("SUMMARY")).strip()
        if not title or _txt(comp.get("STATUS")).upper() == "CANCELLED":
            continue
        ds = comp.get("DTSTART")
        if ds is None:
            continue
        start = ds.dt
        de = comp.get("DTEND")
        end = de.dt if de is not None else None
        start_time: Optional[str] = None
        tz: Optional[str] = None
        if isinstance(start, dt.datetime):
            offset = start.utcoffset()
            utc_stamp = start.tzinfo is not None and offset == dt.timedelta(0) and str(start.tzinfo).upper() in ("UTC", "UTC+00:00", "Z")
            if not utc_stamp:   # UTC damgali saatin yerel karsiligi bilinmez -> saat gosterilmez
                start_time = start.strftime("%H:%M")
                tz = getattr(start.tzinfo, "key", None) or getattr(start.tzinfo, "zone", None)
            start_d = start.date()
            end_d = end.date() if isinstance(end, dt.datetime) else end
        else:   # tum gun: DTEND dahil degildir
            start_d = start
            end_d = (end - dt.timedelta(days=1)) if isinstance(end, dt.date) and end > start else None
        desc = _txt(comp.get("DESCRIPTION"))
        res = classify(title, desc, use_text=bool(src.get("use_text", False)))
        if not res and src.get("default_interest"):
            res = (src["default_interest"], f'{src["default_interest"]}_event')
        if not res:
            continue
        loc = _txt(comp.get("LOCATION")).strip()
        venue, city = (loc.split(",")[0].strip(), loc.split(",")[-1].strip()) if "," in loc else (loc, None)
        out.append(Event(
            title=title, interest=res[0], sub_type=res[1],
            start_date=start_d.isoformat(), end_date=end_d.isoformat() if end_d else None,
            start_time=start_time, timezone=tz, venue=venue or None, city=city or src.get("city"),
            country=src.get("country", ""), summary=desc, url=_txt(comp.get("URL")) or None,
            source=f'ics:{src["name"]}',
        ))
    return out


def collect_one(src: Dict[str, Any], today: dt.date, horizon_days: int) -> List[Event]:
    r = session().get(src["url"], timeout=30)
    r.raise_for_status()
    return parse_ics(r.content, src, today, horizon_days)
