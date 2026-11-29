"""
Ticketmaster Discovery API (ucretsiz anahtar: https://developer.ticketmaster.com ; gunde 5000 istek).
Ulke ulke, anahtar kelimelerle festival / acik hava / kamp / outdoor etkinliklerini ceker.
Anahtar TICKETMASTER_API_KEY ortam degiskeninden okunur (GitHub Secret). Yoksa kaynak atlanir.
"""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from ..classify import classify
from ..model import Event
from ..util import session

log = logging.getLogger("tm")
API = "https://app.ticketmaster.com/discovery/v2/events.json"


def _best_image(images: List[Dict[str, Any]]) -> Optional[str]:
    """16:9 oranli, 640-1100 px genislikte en uygun afis."""
    best, score = None, -1.0
    for im in images or []:
        w = im.get("width") or 0
        if not im.get("url"):
            continue
        s = (2 if im.get("ratio") == "16_9" else 0) + (1 if 500 <= w <= 1200 else 0) + w / 100000.0
        if s > score:
            best, score = im["url"], s
    return best


def _fee(pr: List[Dict[str, Any]]) -> Optional[str]:
    for p in pr or []:
        lo, hi, cur = p.get("min"), p.get("max"), p.get("currency") or ""
        if lo is None:
            continue
        if hi is None or hi == lo:
            return f"{lo:g} {cur}".strip()
        return f"{lo:g}\u2013{hi:g} {cur}".strip()
    return None


def parse_event(o: Dict[str, Any]) -> Optional[Event]:
    """Tek Discovery API kaydi -> Event (uygun degilse None)."""
    name = o.get("name") or ""
    dates = o.get("dates") or {}
    start = dates.get("start") or {}
    sd = start.get("localDate")
    if not sd or dates.get("status", {}).get("code") == "cancelled":
        return None
    cls = (o.get("classifications") or [{}])[0]
    seg = ((cls.get("segment") or {}).get("name") or "").lower()
    genre = (cls.get("genre") or {}).get("name") or ""
    info = o.get("info") or o.get("pleaseNote") or ""
    res = classify(name, f"{genre} {info}", hint="music" if seg == "music" else "")
    if not res:
        return None
    venues = ((o.get("_embedded") or {}).get("venues")) or [{}]
    v = venues[0]
    st = start.get("localTime")
    ev = Event(
        title=name, interest=res[0], sub_type=res[1], start_date=sd,
        end_date=(dates.get("end") or {}).get("localDate"),
        start_time=None if start.get("noSpecificTime") or not st else st[:5],
        timezone=dates.get("timezone"),
        venue=v.get("name"), city=(v.get("city") or {}).get("name"),
        country=(v.get("country") or {}).get("countryCode") or "",
        summary=info or ", ".join(x for x in (genre, (cls.get("subGenre") or {}).get("name")) if x and x != "Undefined"),
        organizer=(o.get("promoter") or {}).get("name"),
        fee=_fee(o.get("priceRanges")), url=o.get("url"), ticket_url=o.get("url"),
        poster=_best_image(o.get("images")), source="ticketmaster",
    )
    return ev


def collect(cfg: Dict[str, Any], today, horizon_days: int) -> List[Event]:
    key = os.environ.get("TICKETMASTER_API_KEY", "").strip()
    if not key:
        raise RuntimeError("TICKETMASTER_API_KEY tanimli degil (kaynak atlandi)")
    s = session()
    start = datetime(today.year, today.month, today.day, tzinfo=timezone.utc)
    end = start + timedelta(days=horizon_days)
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    out: List[Event] = []
    seen_ids = set()
    ok_requests = 0
    for cc in cfg.get("countries", []):
        for kw in cfg.get("keywords", []):
            for page in range(int(cfg.get("max_pages", 3))):
                params = {
                    "apikey": key, "countryCode": cc, "keyword": kw, "size": 100, "page": page,
                    "sort": "date,asc", "startDateTime": start.strftime(fmt), "endDateTime": end.strftime(fmt),
                }
                try:
                    r = s.get(API, params=params, timeout=25)
                    if r.status_code == 429:
                        time.sleep(2.0)
                        r = s.get(API, params=params, timeout=25)
                    r.raise_for_status()
                    data = r.json()
                    ok_requests += 1
                except Exception as e:  # tek istek hatasi butun kaynagi dusurmesin
                    log.warning("TM %s/%s sayfa %d hata: %s", cc, kw, page, e)
                    break
                items = ((data.get("_embedded") or {}).get("events")) or []
                for o in items:
                    if o.get("id") in seen_ids:
                        continue
                    seen_ids.add(o.get("id"))
                    ev = parse_event(o)
                    if ev:
                        out.append(ev)
                pg = data.get("page") or {}
                if page + 1 >= int(pg.get("totalPages", 1)):
                    break
                time.sleep(0.25)   # saniyede en fazla 5 istek siniri
            time.sleep(0.25)
    if ok_requests == 0:
        raise RuntimeError("Ticketmaster: hicbir istek basarili olmadi")
    return out
