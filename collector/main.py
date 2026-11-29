"""Etkinlik toplama botu. Kullanim:  python -m collector.main [--root .] [--today YYYY-MM-DD] [--dry-run]"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Set, Tuple

import yaml

from . import store
from .model import Event
from .sources import ics as ics_src
from .sources import jsonld as jsonld_src
from .sources import manual as manual_src
from .sources import ticketmaster as tm_src
from .sources import wplist as wplist_src

log = logging.getLogger("main")
PRIORITY = ("manual", "wplist", "jsonld", "ics", "ticketmaster")   # ayni etkinlik birden cok kaynakta ise ilk kaynak kazanir


def _prio(src: str) -> int:
    for i, p in enumerate(PRIORITY):
        if src.startswith(p):
            return i
    return len(PRIORITY)


def gather(cfg: Dict[str, Any], root: str, today: date, horizon: int) -> Tuple[List[Event], Set[str], int, int]:
    """Tum kaynaklari calistirir. (etkinlikler, basarili kaynak adlari, denenen kaynak sayisi, basarisiz sayisi)."""
    events: List[Event] = []
    ok: Set[str] = set()
    tried = failed = 0

    def run(name: str, fn):
        nonlocal tried, failed
        tried += 1
        try:
            got = fn()
            events.extend(got)
            ok.add(name)
            log.info("%-28s %d etkinlik", name, len(got))
        except Exception as e:
            failed += 1
            log.error("%-28s HATA: %s", name, e)

    tm = cfg.get("ticketmaster") or {}
    if tm.get("enabled", True) and os.environ.get("TICKETMASTER_API_KEY", "").strip():
        run("ticketmaster", lambda: tm_src.collect(tm, today, horizon))
    elif tm.get("enabled", True):
        log.warning("ticketmaster atlandi: TICKETMASTER_API_KEY secret'i tanimli degil")
    for src in cfg.get("jsonld_pages") or []:
        if src.get("enabled", True):
            run(f'jsonld:{src["name"]}', lambda s=src: jsonld_src.collect_one(s))
    for src in cfg.get("wp_listings") or []:
        if src.get("enabled", True):
            run(f'wplist:{src["name"]}', lambda s=src: wplist_src.collect_one(s, today))
    for src in cfg.get("ics_feeds") or []:
        if src.get("enabled", True):
            run(f'ics:{src["name"]}', lambda s=src: ics_src.collect_one(s, today, horizon))
    mpath = os.path.join(root, cfg.get("manual_file", "data/manual_events.yml"))
    run("manual", lambda: manual_src.collect(mpath))
    return events, ok, tried, failed


def dedupe(events: List[Event], today_s: str) -> List[Event]:
    """Normalize eder, gecersizleri atar, ayni (baslik+gun+ulke) etkinligi kaynak onceligine gore tekilleştirir."""
    best: Dict[str, Event] = {}
    for e in events:
        e.normalize()
        e.seen = today_s
        if not e.valid():
            continue
        cur = best.get(e.id)
        if cur is None or _prio(e.source) < _prio(cur.source):
            best[e.id] = e
    return list(best.values())


def run(root: str, today: date, dry: bool = False) -> int:
    with open(os.path.join(root, "config", "sources.yml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    st = cfg.get("settings") or {}
    horizon = int(st.get("max_future_days", 540))
    docs = os.path.join(root, st.get("docs_dir", "docs"))

    raw, ok, tried, failed = gather(cfg, root, today, horizon)
    fresh = dedupe(raw, today.isoformat())
    existing = store.load(os.path.join(docs, "events.json"))
    merged = store.merge(existing, fresh, ok, today, int(st.get("stale_days", 21)), int(st.get("grace_days", 0)), horizon)
    purged = sum(1 for r in existing.values() if (store.last_day(r) or "") < today.isoformat())
    log.info("toplanan=%d tekil=%d onceki=%d silinen(gecmis)=%d sonuc=%d", len(raw), len(fresh), len(existing), purged, len(merged))
    if dry:
        return 0
    counts = store.write_all(docs, merged, int(st.get("max_total", 4000)), int(st.get("max_per_country", 1500)),
                             datetime.now(timezone.utc))
    log.info("yazildi: %d ulke dosyasi", len(counts))
    # Denenen kaynaklarin HEPSI coktuyse isi basarisiz say (kullanici fark etsin); dosyalar yine de temizlenmis yazildi.
    return 1 if tried > 0 and failed == tried else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--today", default="")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    today = date.fromisoformat(a.today) if a.today else datetime.now(timezone.utc).date()
    return run(a.root, today, a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
