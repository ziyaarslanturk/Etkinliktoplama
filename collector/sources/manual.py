"""Elle yazilan etkinlikler (data/manual_events.yml): resmi sitesi olan ama JSON-LD / takvimi olmayan fuarlar ve bulusmalar icin."""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, List

import yaml

from ..classify import INTERESTS, classify
from ..model import Event

log = logging.getLogger("manual")


def collect(path: str) -> List[Event]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        items = yaml.safe_load(f) or []
    out: List[Event] = []
    for i, o in enumerate(items if isinstance(items, list) else []):
        if not isinstance(o, dict) or o.get("enabled", True) is False:
            continue
        title, sd = str(o.get("title") or ""), str(o.get("start_date") or "")
        interest = o.get("interest")
        res = (interest, o.get("sub_type") or f"{interest}_event") if interest in INTERESTS else classify(title, str(o.get("summary") or ""), use_text=True)
        if not title or not sd or not res:
            log.warning("manual_events.yml #%d atlandi (baslik / start_date / kategori eksik)", i + 1)
            continue
        out.append(Event(
            title=title, interest=res[0], sub_type=res[1], start_date=sd, end_date=(str(o["end_date"]) if o.get("end_date") else None),
            start_time=(str(o["start_time"]) if o.get("start_time") else None), timezone=o.get("timezone"),
            venue=o.get("venue"), city=o.get("city"), country=str(o.get("country") or ""), summary=str(o.get("summary") or ""),
            organizer=o.get("organizer"), fee=o.get("fee"), url=o.get("url"), ticket_url=o.get("ticket_url"),
            poster=o.get("poster"), source="manual",
        ))
    return out
