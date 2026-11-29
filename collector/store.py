"""Saklama: docs/events.json (hepsi) + docs/events/<ULKE>.json. Gecmis etkinlikler her calismada silinir."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Set

from .model import Event
from .util import to_date


def load(path: str) -> Dict[str, Dict[str, Any]]:
    """Onceki events.json -> {id: kayit}. Bozuk / yok ise bos."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {e["id"]: e for e in data.get("events", []) if isinstance(e, dict) and e.get("id")}
    except (OSError, ValueError):
        return {}


def last_day(rec: Dict[str, Any]) -> str:
    sch = rec.get("schedule") or {}
    return sch.get("end_date") or sch.get("start_date") or ""


def merge(existing: Dict[str, Dict[str, Any]], fresh: Iterable[Event], ok_sources: Set[str], today: date,
          stale_days: int = 21, grace_days: int = 0, horizon_days: int = 540) -> Dict[str, Dict[str, Any]]:
    """
    1) Tarihi gecenler SILINIR (bitis gunu < bugun - grace).
    2) Kaynagi bu calismada BASARIYLA okunmus olup artik listesinde gorunmeyen (iptal / kaldirilmis) etkinlik,
       en son gorulmesinden [stale_days] gun sonra silinir. Kaynak hata verdiyse eski kayitlar KORUNUR.
    3) Taze kayitlar eskilerin uzerine yazilir. [horizon_days]'den uzak gelecektekiler alinmaz.
    """
    cutoff = (today - timedelta(days=grace_days)).isoformat()
    far = (today + timedelta(days=horizon_days)).isoformat()
    out: Dict[str, Dict[str, Any]] = {}
    for eid, rec in existing.items():
        ld = last_day(rec)
        if not ld or ld < cutoff:
            continue
        seen = rec.get("last_seen") or ""
        if rec.get("source") in ok_sources and seen:
            try:
                if (today - to_date(seen)).days > stale_days:
                    continue
            except ValueError:
                pass
        out[eid] = rec
    for e in fresh:
        if e.last_day().isoformat() < cutoff or e.start_date > far:
            continue
        out[e.id] = e.to_json()
    return out


def _sort_key(rec: Dict[str, Any]):
    sch = rec.get("schedule") or {}
    return (sch.get("start_date") or "9999", sch.get("start_time") or "", rec.get("title") or "")


def cap(records: List[Dict[str, Any]], limit: int) -> List[Dict[str, Any]]:
    """Dosya cok buyumesin: en yakin tarihliler once, [limit] adede kadar."""
    return sorted(records, key=_sort_key)[:limit]


def _atomic_write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def write_all(docs_dir: str, records: Dict[str, Dict[str, Any]], max_total: int, max_per_country: int,
              now: datetime | None = None) -> Dict[str, int]:
    """events.json + events/<CC>.json yazar; artik bos kalan ulke dosyalarini siler. {ulke: adet} doner."""
    now = now or datetime.now(timezone.utc)
    allrecs = cap(list(records.values()), max_total)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    def dump(recs):
        return json.dumps({"generated_at": stamp, "count": len(recs), "events": recs}, ensure_ascii=False, separators=(",", ":"))

    _atomic_write(os.path.join(docs_dir, "events.json"), dump(allrecs))
    by_cc: Dict[str, List[Dict[str, Any]]] = {}
    for r in allrecs:
        cc = ((r.get("location") or {}).get("country_code") or "").upper()
        if cc:
            by_cc.setdefault(cc, []).append(r)
    ev_dir = os.path.join(docs_dir, "events")
    os.makedirs(ev_dir, exist_ok=True)
    for cc, recs in by_cc.items():
        _atomic_write(os.path.join(ev_dir, f"{cc}.json"), dump(cap(recs, max_per_country)))
    for fn in os.listdir(ev_dir):   # etkinligi kalmayan ulkenin dosyasi silinir (uygulama 404'u "etkinlik yok" sayar)
        if fn.endswith(".json") and fn[:-5] not in by_cc:
            os.remove(os.path.join(ev_dir, fn))
    counts = {cc: len(v) for cc, v in by_cc.items()}
    _write_index(docs_dir, len(allrecs), counts, stamp)
    return counts


def _write_index(docs_dir: str, total: int, counts: Dict[str, int], stamp: str) -> None:
    rows = "".join(f'<li><a href="events/{cc}.json">{cc}</a> \u2013 {n}</li>' for cc, n in sorted(counts.items()))
    html = (
        '<!doctype html><meta charset="utf-8"><title>Etkinlik Toplama</title>'
        f'<h1>Etkinlik Toplama</h1><p>Son guncelleme: {stamp} \u2013 toplam {total} etkinlik</p>'
        f'<p><a href="events.json">events.json</a></p><ul>{rows}</ul>'
    )
    _atomic_write(os.path.join(docs_dir, "index.html"), html)
