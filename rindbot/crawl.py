"""Kaynak türleri: sitemap (alan adı verince siteyi kendisi keşfeder), list, pages, ical, rss."""
import re
import time
from collections import Counter
from datetime import date, timedelta
from urllib.parse import urljoin, urlsplit

from . import config
from .classify import fold
from .dates import extract_dates
from .extract import events_from_html, ics_events, og_image, page_links, rss_links, sitemap_entries, soup_of
from .normalize import parse_dt, to_event

EVENT_URL_RE = re.compile(
    r"(event|etkinlik|veranstaltung|konzert|concert|festival|show|bilet|ticket|agenda|whats-?on|programm|termin|evenement|evento|camping|karavan|caravan|outdoor|bushcraft|climbing|fishing|hiking|trekking|klettern|angeln|wandern|кемпинг|караванинг|аутдор|бушкрафт|альпинизм|рыбалка|поход|треккинг|تخييم|كرفان|تسلق|صيد|رحلات|"
    r"eventi|tapahtuma|evenemang|podujat|wydarzen|akce|rendezv|afisha|афиш|событи|мероприят|spectacle|calendar|takvim|kalender|"
    r"trek|hike|camp|karavan|caravan|outdoor|race|rally|fair|fuar|messe|expo|sagra|fest)", re.I)
SITEMAP_CHILD_RE = re.compile(r"(event|etkinlik|veranstalt|konzert|concert|festival|show|bilet|ticket|agenda|whats|programm|termin|"
                              r"evenement|evento|eventi|afisha|calendar|takvim|kalender|spectacle|fuar|messe)", re.I)
YEAR_RE = re.compile(r"(?<!\d)(20\d\d)(?!\d)")


class SourceStats:
    def __init__(self, name):
        self.d = {"name": name, "urls_found": 0, "candidates": 0, "fetched": 0, "errors": 0, "robots_blocked": 0,
                  "raw": 0, "kept": 0, "reasons": Counter(), "note": ""}

    def reason(self, r):
        self.d["reasons"][r] += 1


class Ctx:
    def __init__(self, fetcher, state, deadline, today=None):
        self.f, self.state, self.deadline = fetcher, state, deadline
        self.today = today or date.today()

    def expired(self):
        return time.time() > self.deadline


def _fresh(ctx, url):
    """True = bu sayfayı bu turda tekrar indirmeye gerek yok."""
    st = ctx.state["urls"].get(url)
    if not st:
        return False
    age_days = (time.time() - st.get("t", 0)) / 86400
    if st.get("s") == "err":
        return age_days < 1
    if st.get("s") == "noevent":
        return age_days < config.NOEVENT_RECHECK_DAYS
    x = st.get("x")
    if x and x < (ctx.today - timedelta(days=1)).isoformat():
        return True                                     # etkinlik geçmişte kaldı: bir daha indirme
    return age_days < config.REFETCH_DAYS


def _remember(ctx, url, status, x=None, n=0):
    ctx.state["urls"][url] = {"t": int(time.time()), "s": status, "x": x, "n": n}


def _handle_raw(ctx, src, st, raws, page_url, out):
    xmax = None
    for raw in raws:
        st.d["raw"] += 1
        sd, _t = parse_dt(raw.get("startDate"), src.get("dayfirst", True), src.get("tz", ""))
        ed, _t = parse_dt(raw.get("endDate"), src.get("dayfirst", True), src.get("tz", ""))
        e_end = ed or sd
        if e_end and (xmax is None or e_end > xmax):
            xmax = e_end
        try:
            ev, why = to_event(raw, src, page_url, ctx.today)
        except Exception as ex:                          # tek bir bozuk kayıt turu bozmasın
            ev, why = None, "error:" + type(ex).__name__
        if ev:
            st.d["kept"] += 1
            out.append(ev)
        else:
            st.reason(why)
    return xmax


LABEL_RX = re.compile(r"^\s*(tarih(?:i|ler)?|date|dates|datum|zeit|when|ne zaman|zaman|fecha|quand|data)\s*[:：\-–]\s*(.+)$", re.I)
PLACE_RX = re.compile(r"^\s*(yer|mekan|konum|adres|location|venue|ort|lieu|lugar|luogo)\s*[:：\-–]\s*(.+)$", re.I)
SKIP_URL = re.compile(r"/(tag|category|kategori|author|page|feed|wp-json|wp-content|attachment|comments)/|\.(jpe?g|png|gif|pdf|zip|webp)(\?|$)|/feed/?$", re.I)


def article_raw(soup, url, src, today):
    """Etkinlik işaretlemesi olmayan duyuru/blog yazısından etkinlik üretir (tarih yazıdan çıkarılır)."""
    def meta(k):
        m = soup.find("meta", attrs={"property": k}) or soup.find("meta", attrs={"name": k})
        return (m.get("content") or "").strip() if m else ""
    h1 = soup.find("h1")
    title = (h1.get_text(" ", strip=True) if h1 else "") or re.split(r"\s[|–—-]\s", meta("og:title") or (soup.title.get_text(strip=True) if soup.title else ""))[0]
    root = soup.find("article") or soup.select_one(".entry-content, .post-content, .content, main") or soup.body
    if not title or root is None:
        return None
    lines = [l.strip() for l in root.get_text("\n", strip=True).split("\n") if l.strip()][:250]
    d, strong, venue = None, False, ""
    for ln in lines:
        m = LABEL_RX.match(ln)
        if m and extract_dates(m.group(2), today):
            d, strong = extract_dates(m.group(2), today), True
            break
    if not d:
        d = extract_dates(title, today)
        strong = bool(d)
    if not d:
        d = extract_dates(" ".join(lines)[:1200], today)
    if not d:
        return None
    for ln in lines:
        m = PLACE_RX.match(ln)
        if m:
            venue = m.group(2).strip()[:120]
            break
    body = " ".join(l for l in lines if not LABEL_RX.match(l) and not PLACE_RX.match(l) and l != title)
    loc = {"@type": "Place", "name": venue, "address": {"addressLocality": venue.split(",")[-1].strip() if "," in venue else ""}} if venue else None
    raw = {"@type": "Event", "name": title, "startDate": d[0], "endDate": d[1], "description": meta("og:description") or body[:400],
           "image": meta("og:image") or meta("twitter:image"), "url": url, "_weak": not strong}
    if loc:
        raw["location"] = loc
    return raw


def fetch_event_page(ctx, src, st, url, out):
    if not ctx.f.allowed(url):
        st.d["robots_blocked"] += 1
        return
    r = ctx.f.get(url, delay=src.get("delay"))
    if r is None or r.status >= 400 or not r.text:
        st.d["errors"] += 1
        _remember(ctx, url, "err")
        return
    st.d["fetched"] += 1
    raws, soup = events_from_html(r.text, r.url or url)
    if not raws and src.get("text_dates"):
        a = article_raw(soup, r.url or url, src, ctx.today)
        raws = [a] if a else []
    if not raws:
        _remember(ctx, url, "noevent")
        return
    if len(raws) == 1 and not raws[0].get("image"):      # etkinlik işaretlemesinde afiş yoksa sayfanın og:image'ı
        img = og_image(soup, r.url or url)
        if img:
            raws[0]["image"] = img
    x = _handle_raw(ctx, src, st, raws, r.url or url, out)
    _remember(ctx, url, "ok", x, len(raws))


# ------------------------------------------------------------------ site haritası
def _discover_sitemaps(ctx, src, st):
    if src.get("sitemaps"):
        return list(src["sitemaps"])
    base = src.get("domain") or src.get("url")
    sm = ctx.f.sitemaps_of(base) if ctx.f.allowed(base.rstrip("/") + "/") else []
    if sm:
        return sm
    root = base.rstrip("/")
    return [root + "/sitemap.xml", root + "/sitemap_index.xml"]


def _collect_sitemap_urls(ctx, src, st):
    inc = re.compile(src["include"], re.I) if src.get("include") else None
    exc = re.compile(src["exclude"], re.I) if src.get("exclude") else None
    child_inc = re.compile(src["sitemap_include"], re.I) if src.get("sitemap_include") else None
    queue = [(u, 0) for u in _discover_sitemaps(ctx, src, st)]
    seen, found, files = set(), {}, 0
    while queue and files < 80 and not ctx.expired():
        u, depth = queue.pop(0)
        if u in seen:
            continue
        seen.add(u)
        r = ctx.f.get(u)
        files += 1
        if r is None or r.status >= 400 or not r.text:
            continue
        kind, entries = sitemap_entries(r.text)
        if kind == "index":
            kids = [(l, lm) for l, lm in entries if (child_inc.search(l) if child_inc else True)]
            pref = [(l, lm) for l, lm in kids if SITEMAP_CHILD_RE.search(l)]
            kids = pref or kids[:8]
            old = (ctx.today - timedelta(days=540)).isoformat()
            for l, lm in kids:
                if depth < 3 and not (lm and lm < old):
                    queue.append((l, depth + 1))
        else:
            for l, lm in entries:
                found.setdefault(l, lm)
    st.d["urls_found"] = len(found)
    cand = []
    old_lm = (ctx.today - timedelta(days=540)).isoformat()
    for u, lm in found.items():
        path = urlsplit(u).path + "?" + urlsplit(u).query
        if inc:
            if not inc.search(u):
                continue
        elif src.get("text_dates"):
            if SKIP_URL.search(u):                      # duyuru/blog sitesi: etkinlik adresleri belirli bir kalıpta olmayabilir
                continue
        elif not EVENT_URL_RE.search(path):
            continue
        if exc and exc.search(u):
            continue
        years = [int(y) for y in YEAR_RE.findall(u)]
        if years and max(years) < ctx.today.year:
            continue
        if lm and lm < old_lm:
            continue
        cand.append((lm or (ctx.today - timedelta(days=30)).isoformat(), u))
    cand.sort(reverse=True)
    return [u for _, u in cand]


def crawl_sitemap(ctx, src, st, out):
    urls = _collect_sitemap_urls(ctx, src, st)
    if not urls and src.get("type", "sitemap") == "sitemap" and not src.get("no_homepage_fallback"):
        base = src.get("domain") or src.get("url")           # site haritası yok/boş: ana sayfadaki etkinlik bağlantılarını tara
        st.d["note"] = "site haritasında etkinlik sayfası yok: ana sayfadaki bağlantılar tarandı"
        crawl_list(ctx, {**src, "urls": [base], "link_regex": src.get("include") or EVENT_URL_RE.pattern, "link_on_path": not src.get("include")}, st, out)
        return
    todo = [u for u in urls if not _fresh(ctx, u)]
    st.d["candidates"] = len(todo)
    for u in todo[: int(src.get("max_pages", config.DEFAULT_MAX_PAGES))]:
        if ctx.expired():
            st.d["note"] = "süre doldu"
            break
        fetch_event_page(ctx, src, st, u, out)


# ------------------------------------------------------------------ liste / sayfalar
def _list_urls(src):
    urls = []
    for u in src.get("urls", []) or [src.get("url")]:
        if u and "{page}" in u:
            first = int(src.get("first_page", 1))
            urls += [u.replace("{page}", str(p)) for p in range(first, first + int(src.get("pages", 3)))]
        elif u:
            urls.append(u)
    return urls


def crawl_list(ctx, src, st, out):
    link_rx = re.compile(src["link_regex"], re.I) if src.get("link_regex") else None
    follow = []
    for lu in _list_urls(src):
        if ctx.expired():
            break
        if not ctx.f.allowed(lu):
            st.d["robots_blocked"] += 1
            continue
        r = ctx.f.get(lu, delay=src.get("delay"))
        if r is None or r.status >= 400 or not r.text:
            st.d["errors"] += 1
            continue
        st.d["fetched"] += 1
        raws, soup = events_from_html(r.text, r.url or lu)
        if len(raws) >= 1:
            _handle_raw(ctx, src, st, raws, r.url or lu, out)
        if link_rx:
            host = urlsplit(lu).netloc
            for l in page_links(soup, r.url or lu):
                sp = urlsplit(l)
                target = (sp.path + "?" + sp.query) if src.get("link_on_path") else l      # alan adındaki 'event' kelimesi her bağlantıyı eşleştirmesin
                if link_rx.search(target) and sp.netloc == host and l not in follow:
                    follow.append(l)
    todo = [u for u in follow if not _fresh(ctx, u)]
    st.d["urls_found"], st.d["candidates"] = len(follow), len(todo)
    for u in todo[: int(src.get("max_pages", config.DEFAULT_MAX_PAGES))]:
        if ctx.expired():
            break
        fetch_event_page(ctx, src, st, u, out)


def crawl_pages(ctx, src, st, out):
    for u in _list_urls(src):
        if ctx.expired():
            break
        st.d["urls_found"] += 1
        if not _fresh(ctx, u):
            fetch_event_page(ctx, src, st, u, out)


# ------------------------------------------------------------------ ICS / RSS
def crawl_ical(ctx, src, st, out):
    for u in _list_urls(src):
        if ctx.expired():
            break
        if not ctx.f.allowed(u):
            st.d["robots_blocked"] += 1
            continue
        r = ctx.f.get(u, delay=src.get("delay"))
        if r is None or r.status >= 400 or not r.text:
            st.d["errors"] += 1
            continue
        st.d["fetched"] += 1
        raws = ics_events(r.text)
        for raw in raws:
            if not raw.get("url"):
                raw["url"] = u
        _handle_raw(ctx, src, st, raws, u, out)


def crawl_rss(ctx, src, st, out):
    links = []
    for u in _list_urls(src):
        if ctx.expired():
            break
        if not ctx.f.allowed(u):
            st.d["robots_blocked"] += 1
            continue
        r = ctx.f.get(u, delay=src.get("delay"))
        if r is None or r.status >= 400 or not r.text:
            st.d["errors"] += 1
            continue
        st.d["fetched"] += 1
        links += [l for l in rss_links(r.text) if l not in links]
    todo = [u for u in links if not _fresh(ctx, u)]
    st.d["urls_found"], st.d["candidates"] = len(links), len(todo)
    for u in todo[: int(src.get("max_pages", config.DEFAULT_MAX_PAGES))]:
        if ctx.expired():
            break
        fetch_event_page(ctx, src, st, u, out)


# ------------------------------------------------------------------ HTML tablosu (TOBB Fuar Takvimi gibi)
_DMY = re.compile(r"(\d{1,2})[./](\d{1,2})[./](\d{4})")


def _tr_title(s):
    """'İSTANBUL' -> 'İstanbul' (Türkçe büyük/küçük harf kuralı)."""
    if not s or not s.isupper():
        return s
    low = s.replace("İ", "i").replace("I", "ı").lower()
    return ("İ" if low[0] == "i" else low[0].upper()) + low[1:]


def _iso(g):
    return f"{g[2]}-{int(g[1]):02d}-{int(g[0]):02d}"


def parse_table_events(html, base_url, country=""):
    """Başlık satırından sütunları tanır (Fuar Adı / Başlangıç / Bitiş / Tarih / Şehir / Fuar Merkezi / Organizatör). Tanınmazsa boş döner."""
    out = []
    for table in soup_of(html).find_all("table"):
        cols = {}
        for tr in table.find_all("tr"):
            cells = tr.find_all(["td", "th"])
            texts = [fold(c.get_text(" ", strip=True)) for c in cells]
            if not cols:
                if any(("fuar" in t or "etkinlik" in t) and ("ad" in t or "isim" in t) for t in texts):
                    for i, t in enumerate(texts):
                        if (("fuar" in t or "etkinlik" in t) and ("ad" in t or "isim" in t)) or t in ("adi", "ad"):
                            cols.setdefault("title", i)
                        elif "baslangic" in t:
                            cols["start"] = i
                        elif "bitis" in t:
                            cols["end"] = i
                        elif "tarih" in t:
                            cols.setdefault("date", i)
                        elif t in ("il", "sehir") or "sehir" in t:
                            cols["city"] = i
                        elif "alan" in t or "merkez" in t or "mekan" in t or t == "yer":
                            cols["venue"] = i
                        elif "organizator" in t or "duzenleyen" in t:
                            cols["org"] = i
                continue
            if "title" not in cols or ("start" not in cols and "date" not in cols):
                continue

            def cell(k):
                i = cols.get(k)
                return cells[i].get_text(" ", strip=True) if i is not None and i < len(cells) else ""
            title = cell("title")
            if "start" in cols:
                a, b = _DMY.search(cell("start")), _DMY.search(cell("end"))
                start, end = (_iso(a.groups()) if a else None), (_iso(b.groups()) if b else None)
            else:
                ds = _DMY.findall(cell("date"))
                start, end = (_iso(ds[0]) if ds else None), (_iso(ds[-1]) if len(ds) > 1 else None)
            if not title or not start:
                continue
            link = cells[cols["title"]].find("a", href=True)
            raw = {"@type": "Event", "name": title, "startDate": start, "endDate": end or start,
                   "location": {"@type": "Place", "name": cell("venue"),
                                "address": {"addressLocality": _tr_title(cell("city")), "addressCountry": country}},
                   "url": urljoin(base_url, link["href"]) if link else base_url}
            if cell("org"):
                raw["organizer"] = cell("org")
            out.append(raw)
    return out


def crawl_table(ctx, src, st, out):
    tpl = src.get("url_template") or src.get("url")
    years = range(ctx.today.year, ctx.today.year + 1 + int(src.get("years_ahead", 1)))
    urls = [tpl.format(year=y) for y in years] if "{year}" in tpl else [tpl]
    for url in urls:
        if ctx.expired() or _fresh(ctx, url):
            continue
        if not ctx.f.allowed(url):
            st.d["robots_blocked"] += 1
            continue
        r = ctx.f.get(url, delay=src.get("delay"))
        if r is None or r.status >= 400 or not r.text:
            st.d["errors"] += 1
            _remember(ctx, url, "err")
            continue
        st.d["fetched"] += 1
        raws = parse_table_events(r.text, r.url or url, src.get("country", ""))
        st.d["urls_found"] += len(raws)
        x = _handle_raw(ctx, src, st, raws, r.url or url, out)
        _remember(ctx, url, "ok" if raws else "noevent", x, len(raws))


CRAWLERS = {"table": crawl_table, "sitemap": crawl_sitemap, "list": crawl_list, "pages": crawl_pages, "ical": crawl_ical, "rss": crawl_rss}


def crawl_source(ctx, src):
    """-> (etkinlik listesi, istatistik sözlüğü). Hata verse bile turu durdurmaz."""
    st = SourceStats(src["name"])
    out = []
    try:
        fn = CRAWLERS[src.get("type", "sitemap")]
        fn(ctx, src, st, out)
    except Exception as ex:
        st.d["note"] = f"hata: {type(ex).__name__}: {str(ex)[:160]}"
    st.d["reasons"] = dict(st.d["reasons"])
    return out, st.d

