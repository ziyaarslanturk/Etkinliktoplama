"""Kalıcı durum, tekilleştirme ve uygulamanın okuduğu çıktı dosyaları (events.json, events/XX.json)."""
import difflib
import glob
import json
import os
import re
from collections import defaultdict
from urllib.parse import urlsplit
from datetime import datetime, timedelta, timezone

from . import config
from .classify import fold


def jload(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def jsave(path, obj, indent=None):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":") if indent is None else None, indent=indent)
    os.replace(path + ".tmp", path)


# ------------------------------------------------------------------ birleştirme
def _filled(e):
    n = 0
    for v in (e.get("poster_url"), e["details"].get("summary"), e["details"].get("organizer"), e["details"].get("entry_fee"),
              e["schedule"].get("start_time"), e["location"].get("venue_name"), e["location"].get("city"),
              e["links"].get("ticket_or_register_url")):
        n += 1 if v else 0
    return n


def _lang_pref(e):
    """Aynı etkinliğin farklı dil sayfaları arasında: TR için Türkçe, diğer ülkeler için İngilizce başlık tercih edilir."""
    m = re.search(r"/(?:([a-z]{2})(?:[-_][a-z]{2})?)(?:/|$)", urlsplit(e.get("links", {}).get("official_url") or "").path.lower())
    lang = m.group(1) if m else ""
    want = "tr" if e.get("location", {}).get("country_code") == "TR" else "en"
    return 2 if lang == want else 1 if lang == "en" else 0


def _rank(e):
    return (_lang_pref(e), _filled(e), len(e.get("title", "")), e.get("source", {}).get("name", ""), e.get("id", ""))


def merge_pair(a, b):
    """İki kaynaktan gelen aynı etkinliği tek kayıtta topla. Sonuç, birleştirme SIRASINDAN bağımsızdır
    (aksi halde her turda kaynak adı yer değiştirip dosya gereksiz değişirdi)."""
    base, other = (a, b) if _rank(a) >= _rank(b) else (b, a)
    out = json.loads(json.dumps(base))
    for sec in ("details", "location", "links", "schedule"):
        for k, v in other.get(sec, {}).items():
            if v and not out[sec].get(k):
                out[sec][k] = v
    if not out.get("poster_url") and other.get("poster_url"):
        out["poster_url"] = other["poster_url"]
    if len(other["details"].get("summary", "")) > len(out["details"].get("summary", "")):
        out["details"]["summary"] = other["details"]["summary"]
    names = set(a.get("also", [])) | set(b.get("also", [])) | {a.get("source", {}).get("name"), b.get("source", {}).get("name")}
    names -= {None, "", out.get("source", {}).get("name")}
    if names:
        out["also"] = sorted(names)[:4]
    else:
        out.pop("also", None)
    if "_seen" in a or "_seen" in b:
        out["_seen"] = max(a.get("_seen", ""), b.get("_seen", ""))
    if a.get("_foreign") and b.get("_foreign"):
        out["_foreign"] = True
    else:
        out.pop("_foreign", None)
    return out


def _tkey(e):
    return re.sub(r"[^\w]+", " ", fold(e["title"])).strip()


def dedupe(events):
    groups = defaultdict(list)
    for e in events:
        groups[(e["location"]["country_code"], e["schedule"]["start_date"])].append(e)
    out = []
    for grp in groups.values():
        merged = []
        for e in grp:
            k = _tkey(e)
            for i, m in enumerate(merged):
                mk = _tkey(m)
                same_city = (not e["location"].get("city") or not m["location"].get("city") or
                             fold(e["location"]["city"]) == fold(m["location"]["city"]))
                if same_city and (k == mk or difflib.SequenceMatcher(None, k, mk).ratio() >= 0.88 or
                                  (min(len(k), len(mk)) >= 12 and (k in mk or mk in k))):
                    merged[i] = merge_pair(m, e)
                    break
            else:
                merged.append(e)
        out.extend(merged)
    return _merge_translations(out)


def _merge_translations(evs):
    """Aynı etkinliğin dil kopyaları: aynı ülke + aynı tarih aralığı + AYNI AFİŞ, ya da aynı gün/saat/mekân/şehir."""
    res, idx = [], {}
    for e in evs:
        sd, loc = e["schedule"], e["location"]
        keys = []
        if e.get("poster_url"):
            keys.append(("p", loc["country_code"], sd["start_date"], sd.get("end_date"), e["poster_url"]))
        if sd.get("start_time") and loc.get("venue_name"):
            keys.append(("v", loc["country_code"], sd["start_date"], sd["start_time"], fold(loc["venue_name"]), fold(loc.get("city") or "")))
        hit = next((idx[k] for k in keys if k in idx), None)
        if hit is None:
            res.append(e); hit = len(res) - 1
        else:
            res[hit] = merge_pair(res[hit], e)
        for k in keys:
            idx[k] = hit
    return res


# ------------------------------------------------------------------ veritabanı
def import_existing(out_dir, db, today):
    """Depoda önceden bulunan (bu bota ait olmayan) etkinlikleri kaybetmemek için içeri al."""
    files = [os.path.join(out_dir, "events.json")] + sorted(glob.glob(os.path.join(out_dir, "events", "??.json")))
    n = 0
    for f in files:
        for e in (jload(f, {}) or {}).get("events", []):
            if not isinstance(e, dict) or not e.get("id") or not e.get("title"):
                continue
            if (e.get("source") or {}).get("bot") == config.MARKER or e["id"] in db:
                continue
            try:
                end = (e.get("schedule") or {}).get("end_date") or (e.get("schedule") or {}).get("start_date") or ""
                if not end or end < (today - timedelta(days=1)).isoformat():
                    continue
                for sec in ("schedule", "location", "details", "links", "classification"):
                    e.setdefault(sec, {})
                e["_foreign"] = True
                e["_seen"] = today.isoformat()
                db[e["id"]] = e
                n += 1
            except Exception:
                continue
    return n


def _core(e):
    return {k: v for k, v in e.items() if k not in ("updated", "_seen")}


def update_db(db, events, today):
    for e in events:
        e = dict(e)
        e["_seen"] = today.isoformat()
        old = db.get(e["id"])
        m = merge_pair(e, old) if old and not old.get("_foreign") else e
        if old and old.get("updated") and _core(m) == _core(old):
            m["updated"] = old["updated"]                # içerik aynı: "updated" damgası değişmez
        m["_seen"] = today.isoformat()
        db[e["id"]] = m


def prune_db(db, today, strict=False, max_ahead=None):
    """strict (baskı modu): biten etkinlik hemen silinir ve max_ahead günden uzaktakiler atılır."""
    cut = today.isoformat()
    far = (today + timedelta(days=max_ahead)).isoformat() if max_ahead else None
    grace = (today - timedelta(days=config.GRACE_DAYS)).isoformat()
    dead = []
    for i, e in enumerate(list(db)):
        ev = db[e]
        end = ev["schedule"].get("end_date") or ev["schedule"].get("start_date") or ""
        start = ev["schedule"].get("start_date") or ""
        if not end or end < cut or (far and start > far) or (not ev.get("_foreign") and ev.get("_seen", "") < grace):
            dead.append(e)
    for e in dead:
        db.pop(e, None)
    return len(dead)


# ------------------------------------------------------------------ çıktı
def _public(e):
    o = {k: v for k, v in e.items() if not k.startswith("_")}
    for sec in ("location",):
        o[sec] = {k: v for k, v in o[sec].items() if v is not None and v != ""} if isinstance(o.get(sec), dict) else o.get(sec)
    return o


def _best(counter):
    """Aynı ismin farklı yazımlarından en yaygın olanı; eşitse aksanlı/yerel olanı, sonra uzun olanı seç."""
    return max(counter, key=lambda v: (counter[v], sum(1 for ch in v if ord(ch) > 127), len(v)))


def standardize(evs):
    """'Istanbul' / 'İstanbul' / 'ISTANBUL' gibi yazım farklarını tek yazıma indirir (kopya üzerinde çalışır)."""
    evs = [json.loads(json.dumps(e)) for e in evs]
    for sec, k, per_country in (("location", "city", True), ("location", "venue_name", True), ("details", "organizer", False)):
        groups = defaultdict(lambda: defaultdict(int))
        keyf = lambda e, v: ((e["location"].get("country_code", ""), fold(v)) if per_country else fold(v))
        for e in evs:
            v = (e.get(sec) or {}).get(k)
            if v:
                groups[keyf(e, v)][v] += 1
        best = {key: _best(c) for key, c in groups.items()}
        for e in evs:
            v = (e.get(sec) or {}).get(k)
            if v:
                e[sec][k] = best[keyf(e, v)]
    return evs


def build_feeds(db, today):
    today_str = today.isoformat()
    evs = []
    for e in db.values():
        sched = e.get("schedule", {})
        loc = e.get("location", {})
        if not sched.get("start_date") or not loc.get("country_code"):
            continue
        end = sched.get("end_date") or sched.get("start_date") or ""
        if end and end < today_str:
            continue
        evs.append(e)
    evs = dedupe(standardize(evs))
    evs.sort(key=lambda e: (e["schedule"]["start_date"], e["schedule"].get("start_time") or "99:99", e["title"]))
    by = defaultdict(list)
    for e in evs:
        by[e["location"]["country_code"]].append(e)
    per = {cc: v[:config.MAX_PER_COUNTRY] for cc, v in by.items()}
    allv = []
    for cc, v in per.items():
        allv.extend(v[:config.PER_COUNTRY_IN_ALL])
    allv.sort(key=lambda e: (e["schedule"]["start_date"], e["schedule"].get("start_time") or "99:99"))
    return per, allv[:config.MAX_ALL]


def _dump(payload):
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def fit(events, header, today, soft=None, hard=None):
    """Dosya boyutu güvencesi. events tarihe göre artan sıralı olmalı.
    -> (sığan_etkinlikler, bayt, baskı_modu_gerekti_mi).  Hiçbir zaman `hard` sınırı aşılmaz."""
    soft = (soft if soft is not None else config.SOFT_LIMIT_MB) * 1048576
    hard = (hard if hard is not None else config.HARD_LIMIT_MB) * 1048576

    def size(evs):
        return len(_dump({**header, "count": len(evs), "events": [_public(e) for e in evs]}).encode("utf-8"))

    n = size(events)
    if n <= soft:
        return events, n, False
    far = (today + timedelta(days=config.PRESSURE_LOOKAHEAD_DAYS)).isoformat()
    now = today.isoformat()
    evs = [e for e in events if e["schedule"]["start_date"] <= far and (e["schedule"].get("end_date") or e["schedule"]["start_date"]) >= now]
    n = size(evs)
    while n > hard and evs:                       # hâlâ büyükse en uzak tarihliler atılır
        evs = evs[: int(len(evs) * 0.9)]
        n = size(evs)
    return evs, n, True


def write_outputs(db, out_dir, today, soft=None, hard=None):
    per, allv = build_feeds(db, today)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    os.makedirs(os.path.join(out_dir, "events"), exist_ok=True)
    keep, stat = set(), {"pressure": False, "max_bytes": 0}

    def put(path, header, evs):
        """Boyut güvencesi + içerik değişmediyse dosyaya dokunma (gereksiz commit olmasın)."""
        evs, nbytes, pressured = fit(evs, header, today, soft, hard)
        stat["pressure"] |= pressured
        stat["max_bytes"] = max(stat["max_bytes"], nbytes)
        payload = {**header, "count": len(evs), "events": [_public(e) for e in evs]}
        old = jload(path, None)
        if not (isinstance(old, dict) and old.get("events") == payload["events"]):
            jsave(path, payload)
        return len(evs)

    total = 0
    for cc, v in per.items():
        total += put(os.path.join(out_dir, "events", f"{cc}.json"), {"generated": stamp, "country": cc}, v)
        keep.add(f"{cc}.json")
    for f in glob.glob(os.path.join(out_dir, "events", "??.json")):       # etkinliği kalmayan ülkenin eski dosyası silinir
        if os.path.basename(f) not in keep:
            os.remove(f)
    n_all = put(os.path.join(out_dir, "events.json"), {"generated": stamp}, allv)
    return {"countries": len(per), "all": n_all, "total": total, **stat}
