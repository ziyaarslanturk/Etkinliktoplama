"""Kaynak türleri: sitemap (alan adı verince siteyi kendisi keşfeder), list, pages, ical, rss."""
import re
import time
from collections import Counter
from datetime import date, timedelta
from urllib.parse import urlsplit

from . import config
from .extract import events_from_html, ics_events, og_image, page_links, rss_links, sitemap_entries
from .normalize import parse_dt, to_event

EVENT_URL_RE = re.compile(
    r"(event|etkinlik|veranstaltung|konzert|concert|festival|show|bilet|ticket|agenda|whats-?on|programm|termin|evenement|evento|"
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
                if link_rx.search(l) and urlsplit(l).netloc == host and l not in follow:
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


CRAWLERS = {"sitemap": crawl_sitemap, "list": crawl_list, "pages": crawl_pages, "ical": crawl_ical, "rss": crawl_rss}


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

