"""Ham etkinliği uygulamanın okuduğu şemaya çevirir (Social.kt RindRepo.fromPipeline ile uyumlu)."""
import hashlib
import html as htmlmod
import re
from datetime import date, datetime, timedelta
from urllib.parse import urljoin, urlsplit

import pycountry
from dateutil import parser as dparser

from . import config
from .classify import classify, fold
from .extract import _types

ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[T\s](\d{1,2}):(\d{2}))?")
DMY = re.compile(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?:[T\s,]+(?:saat\s*)?(\d{1,2})[:.](\d{2}))?")
COMPACT = re.compile(r"^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2}))?")
GENERIC_TLD = {"io", "tv", "fm", "me", "co", "ai", "ly", "to", "cc", "ws", "gg", "gl", "im", "is", "it_"}
SYN = {"turkiye": "TR", "turkey": "TR", "almanya": "DE", "deutschland": "DE", "germany": "DE", "fransa": "FR", "ingiltere": "GB",
       "birlesik krallik": "GB", "united kingdom": "GB", "uk": "GB", "england": "GB", "scotland": "GB", "wales": "GB",
       "yunanistan": "GR", "rusya": "RU", "russia": "RU", "россия": "RU", "usa": "US", "abd": "US", "united states": "US",
       "ispanya": "ES", "italya": "IT", "hollanda": "NL", "netherlands": "NL", "avusturya": "AT", "isvicre": "CH",
       "switzerland": "CH", "belcika": "BE", "polonya": "PL", "cekya": "CZ", "macaristan": "HU", "hirvatistan": "HR",
       "bulgaristan": "BG", "romanya": "RO", "gurcistan": "GE", "azerbaycan": "AZ", "kktc": "CY", "kibris": "CY",
       "birlesik arap emirlikleri": "AE", "suudi arabistan": "SA", "misir": "EG", "fas": "MA", "tunus": "TN", "cezayir": "DZ"}


def clean_text(s, n=None):
    if s is None:
        return ""
    if isinstance(s, dict):
        s = s.get("@value") or s.get("name") or ""
    if isinstance(s, list):
        s = " ".join(str(x) for x in s)
    s = htmlmod.unescape(str(s))
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if n and len(s) > n:
        s = s[:n].rsplit(" ", 1)[0].rstrip(",;:-– ") + "…"
    return s


# ------------------------------------------------------------------ tarih
def parse_dt(v, dayfirst=True, tz=""):
    """-> ('YYYY-MM-DD', 'HH:MM' | '') ; çözülemezse (None, ''). Saat, kaynakta yazdığı yerel duvar saatidir."""
    if v is None:
        return None, ""
    if isinstance(v, dict):
        v = v.get("@value") or ""
    s = str(v).strip()
    if not s:
        return None, ""
    y = mo = d = hh = mi = None
    for rx in (ISO, COMPACT, DMY):
        m = rx.search(s)
        if m:
            g = m.groups()
            if rx is DMY:
                d, mo, y, hh, mi = g
                if not dayfirst:
                    d, mo = mo, d
            else:
                y, mo, d, hh, mi = g
            break
    if y is None:
        try:
            dt = dparser.parse(s, dayfirst=dayfirst, fuzzy=True, default=datetime(1900, 1, 1))
            if dt.year == 1900:
                return None, ""
            y, mo, d = dt.year, dt.month, dt.day
            hh, mi = (dt.hour, dt.minute) if re.search(r"\d:\d", s) else (None, None)
        except (ValueError, OverflowError, TypeError):
            return None, ""
    try:
        day = date(int(y), int(mo), int(d))
    except ValueError:
        return None, ""
    if not (2000 <= day.year <= 2100):
        return None, ""
    tm = ""
    if hh is not None and mi is not None:
        h, mn = int(hh), int(mi)
        if s.endswith("Z") and tz:                      # UTC verilmiş, kaynağın saat dilimi biliniyorsa yerel saate çevir
            try:
                from zoneinfo import ZoneInfo
                loc = datetime(day.year, day.month, day.day, h, mn, tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo(tz))
                day, h, mn = loc.date(), loc.hour, loc.minute
            except Exception:
                pass
        if 0 <= h < 24 and 0 <= mn < 60 and not (h == 0 and mn == 0):    # 00:00 = saat bilinmiyor
            tm = f"{h:02d}:{mn:02d}"
    return day.isoformat(), tm


# ------------------------------------------------------------------ ülke
def to_cc(v, fuzzy=True):
    if isinstance(v, dict):
        v = v.get("name") or v.get("@id") or ""
    if isinstance(v, list):
        v = v[0] if v else ""
    s = str(v or "").strip()
    if not s:
        return ""
    if len(s) == 2 and s.isalpha():
        s = s.upper()
        s = "GB" if s == "UK" else s
        return s if pycountry.countries.get(alpha_2=s) else ""
    if len(s) == 3 and s.isalpha():
        c = pycountry.countries.get(alpha_3=s.upper())
        return c.alpha_2 if c else ""
    f = fold(s)
    if f in SYN:
        return SYN[f]
    try:
        return pycountry.countries.lookup(s).alpha_2
    except LookupError:
        pass
    if not fuzzy:
        return ""
    try:
        return pycountry.countries.search_fuzzy(s)[0].alpha_2 if len(s) > 4 else ""
    except LookupError:
        return ""


def cc_from_host(host):
    parts = (host or "").lower().split(".")
    tld = parts[-1] if parts else ""
    if len(tld) == 2 and tld not in GENERIC_TLD:
        return "GB" if tld == "uk" else to_cc(tld)
    return ""


# ------------------------------------------------------------------ alanlar
BAD_IMG = re.compile(r"(logo|placeholder|default[-_]?(image|img)|no[-_]?image|blank|spacer|favicon|sprite|avatar|\.svg($|\?))", re.I)


def poster_url(raw, base):
    cands = []

    def collect(x):
        if isinstance(x, str):
            cands.append(x)
        elif isinstance(x, dict):
            collect(x.get("url") or x.get("contentUrl") or x.get("@id") or "")
        elif isinstance(x, list):
            for i in x:
                collect(i)
    collect(raw.get("image"))
    collect(raw.get("thumbnailUrl"))
    for c in cands:
        c = c.strip()
        if not c or c.startswith("data:"):
            continue
        u = urljoin(base, c)
        if u.startswith("http://"):
            u = "https://" + u[7:]                       # Android düz http görsel yüklemez
        if not u.startswith("https://") or len(u) > 600 or BAD_IMG.search(u):
            continue
        return u
    return None


def price_text(offers):
    items = offers if isinstance(offers, list) else [offers] if isinstance(offers, dict) else []
    prices, cur, link = [], "", ""
    for o in items:
        if not isinstance(o, dict):
            continue
        link = link or (o.get("url") if isinstance(o.get("url"), str) else "")
        cur = cur or str(o.get("priceCurrency") or "")
        for k in ("price", "lowPrice"):
            v = o.get(k)
            if v in (None, ""):
                continue
            try:
                prices.append(float(str(v).replace(",", ".").replace(" ", "")))
            except ValueError:
                pass
    if prices and all(p == 0 for p in prices):
        return "Free", link
    if prices:
        p = min(prices)
        return (f"{p:.0f}" if p == int(p) else f"{p:.2f}") + (f" {cur}" if cur else ""), link
    return "", link


LEGAL = re.compile(r"[\s,.\-–]*\b(a\.?\s?ş\.?|ltd\.?(\s?şti\.?)?|şti\.?|gmbh|e\.?\s?v\.?|inc\.?|llc|ltd|s\.?\s?a\.?|b\.?\s?v\.?|ag|oy|ab)$", re.I)


def clean_org(s):
    s = clean_text(s, 120).strip(" \"'“”«»")
    for _ in range(2):
        s = LEGAL.sub("", s).strip(" ,.-–")
    return s


def _name_of(v):
    if isinstance(v, list):
        v = v[0] if v else ""
    if isinstance(v, dict):
        v = v.get("name") or ""
    return clean_text(v, 120)


def _location(raw):
    loc = raw.get("location")
    if isinstance(loc, list):
        loc = next((x for x in loc if isinstance(x, dict) and "virtuallocation" not in _types(x)), loc[0] if loc else None)
    venue = city = region = country = street = ""
    lat = lon = None
    online = False
    if isinstance(loc, dict):
        online = "virtuallocation" in _types(loc)
        venue = clean_text(loc.get("name"), 120)
        addr = loc.get("address")
        if isinstance(addr, dict):
            city = clean_text(addr.get("addressLocality"), 80)
            region = clean_text(addr.get("addressRegion"), 80)
            country = addr.get("addressCountry") or ""
            street = clean_text(addr.get("streetAddress"), 120)
        elif isinstance(addr, str):
            street = clean_text(addr, 160)
            parts = [p.strip() for p in addr.split(",") if p.strip()]
            if parts and to_cc(parts[-1], fuzzy=False):
                country = country or parts[-1]
                parts = parts[:-1]
            if parts and not parts[-1].isdigit():
                city = parts[-1]
        geo = loc.get("geo")
        if isinstance(geo, dict):
            try:
                lat, lon = float(geo.get("latitude")), float(geo.get("longitude"))
            except (TypeError, ValueError):
                pass
        country = country or loc.get("addressCountry") or ""
    elif isinstance(loc, str):
        venue = clean_text(loc, 160)
        parts = [p.strip() for p in venue.split(",") if p.strip()]
        if len(parts) >= 2 and to_cc(parts[-1], fuzzy=False):
            country = parts[-1]
            parts = parts[:-1]
        if len(parts) >= 2:
            city = parts[-1]
    if lat is None and isinstance(raw.get("geo"), dict):
        try:
            lat, lon = float(raw["geo"]["latitude"]), float(raw["geo"]["longitude"])
        except (TypeError, ValueError, KeyError):
            pass
    city = re.sub(r"^\d[\d\- ]{2,8}\s+", "", city or region or "").strip()      # posta kodunu at
    return {"venue": venue or street, "city": city, "country": country, "lat": lat, "lon": lon, "online": online}


ONLINE_TITLE = re.compile(r"(?<!\w)(webinar|online|livestream|live stream|canli yayin|cevrimici|virtual|sanal)(?!\w)")


def make_id(title, start_date, cc, city):
    key = "|".join([re.sub(r"[^\w]+", " ", fold(title)).strip(), start_date, cc, re.sub(r"[^\w]+", " ", fold(city)).strip()])
    return "rb-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:14]


def to_event(raw, src, page_url, today=None):
    """-> (event | None, neden)"""
    today = today or date.today()
    title = clean_text(raw.get("name") or raw.get("headline"), 150)
    if len(title) < 4 or title.isdigit():
        return None, "no_title"
    tz = src.get("tz", "")
    dayfirst = src.get("dayfirst", True)
    sd, st = parse_dt(raw.get("startDate"), dayfirst, tz)
    if not sd:
        return None, "no_date"
    ed, et = parse_dt(raw.get("endDate"), dayfirst, tz)
    ed = ed or sd
    if ed < sd:
        ed = sd
    start, end = date.fromisoformat(sd), date.fromisoformat(ed)
    if end < today:
        return None, "past"
    if start > today + timedelta(days=config.LOOKAHEAD_DAYS):
        return None, "far"
    if (end - start).days > config.MAX_DURATION_DAYS:
        return None, "long"
    status = str(raw.get("eventStatus") or "")
    if "Cancel" in status or "Postponed" in status:
        return None, "cancelled"
    loc = _location(raw)
    mode = str(raw.get("eventAttendanceMode") or "")
    if ("OnlineEventAttendanceMode" in mode and "Mixed" not in mode) or (loc["online"] and not loc["venue"]) or \
            (ONLINE_TITLE.search(fold(title)) and not (loc["venue"] or loc["city"])):
        return None, "online"
    cc = to_cc(loc["country"]) or to_cc(src.get("country")) or cc_from_host(urlsplit(page_url).netloc)
    if not cc:
        return None, "no_country"
    kw = raw.get("keywords")
    kws = [str(x) for x in kw] if isinstance(kw, list) else [str(kw)] if kw else []
    desc = clean_text(raw.get("description"), 1500)
    interest_sub = classify(title, desc, kws, _types(raw), str(raw.get("genre") or ""))
    hint = src.get("interest")
    if interest_sub is None and hint and not raw.get("_weak"):
        interest_sub = (hint, src.get("sub_type", "event"))
    if interest_sub is None:
        if not config.INCLUDE_OTHER:
            return None, "other_category"
        interest_sub = ("other", "event")
    fee, ticket = price_text(raw.get("offers"))
    organizer = clean_org(_name_of(raw.get("organizer")) or _name_of(raw.get("performer")))
    official = raw.get("url") if isinstance(raw.get("url"), str) and raw["url"].startswith("http") else page_url
    ev = {
        "id": make_id(title, sd, cc, loc["city"]),
        "title": title,
        "poster_url": poster_url(raw, page_url),
        "classification": {"interest": interest_sub[0], "sub_type": interest_sub[1]},
        "schedule": {"start_date": sd, "start_time": st, "end_date": ed, "timezone": tz},
        "location": {"venue_name": loc["venue"], "city": loc["city"], "country_code": cc,
                     "latitude": loc["lat"], "longitude": loc["lon"]},
        "details": {"organizer": organizer, "summary": clean_text(desc, 300), "entry_fee": fee},
        "links": {"official_url": official, "ticket_or_register_url": ticket or None},
        "source": {"name": src.get("name", ""), "url": page_url, "bot": config.MARKER},
        "updated": today.isoformat(),
    }
    return ev, "ok"
