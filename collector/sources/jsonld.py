"""
Herhangi bir etkinlik sayfasindaki schema.org JSON-LD "Event" verisini okur (fuar siteleri, dernekler, bilet siteleri...).
config/sources.yml > jsonld_pages listesine sayfa adresi eklenir. robots.txt'e uyulur.
"""
from __future__ import annotations

import json
import logging
import urllib.robotparser
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from ..classify import classify
from ..model import Event
from ..util import USER_AGENT, parse_wall, session

log = logging.getLogger("jsonld")
EVENT_TYPES = ("Event", "MusicEvent", "Festival", "SportsEvent", "ExhibitionEvent", "SocialEvent", "TradeShow",
               "EducationEvent", "FoodEvent", "SaleEvent", "LiteraryEvent", "ScreeningEvent", "TheaterEvent",
               "VisualArtsEvent", "ComedyEvent", "BusinessEvent", "DanceEvent", "CourseInstance")


def _walk(node: Any) -> Iterable[Dict[str, Any]]:
    """@graph / liste / ic ice nesnelerin icindeki tum sozlukleri dolasir."""
    if isinstance(node, list):
        for x in node:
            yield from _walk(x)
    elif isinstance(node, dict):
        yield node
        for k in ("@graph", "itemListElement", "item", "subEvent"):
            if k in node:
                yield from _walk(node[k])


def _is_event(d: Dict[str, Any]) -> bool:
    t = d.get("@type")
    ts = t if isinstance(t, list) else [t]
    return any(str(x).split("/")[-1] in EVENT_TYPES for x in ts if x)


def _s(v: Any) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, (list, tuple)):
        return _s(v[0]) if v else None
    if isinstance(v, dict):
        return _s(v.get("name") or v.get("@id") or v.get("url"))
    return str(v)


def _fee(offers: Any) -> Optional[str]:
    for o in (offers if isinstance(offers, list) else [offers]):
        if not isinstance(o, dict):
            continue
        if o.get("isAccessibleForFree") is True:
            return "Free"
        price, cur = o.get("price") or o.get("lowPrice"), o.get("priceCurrency") or ""
        if price not in (None, ""):
            try:
                p = float(str(price).replace(",", "."))
                return ("Free" if p == 0 else f"{p:g} {cur}".strip())
            except ValueError:
                return f"{price} {cur}".strip()
    return None


def _event_from_ld(d: Dict[str, Any], src: Dict[str, Any], page_url: str) -> Optional[Event]:
    name = _s(d.get("name"))
    sd, st = parse_wall(_s(d.get("startDate")))
    if not name or not sd:
        return None
    ed, _ = parse_wall(_s(d.get("endDate")))
    loc = d.get("location")
    loc = loc[0] if isinstance(loc, list) and loc else loc
    venue = city = None
    cc = ""
    if isinstance(loc, dict):
        venue = _s(loc.get("name"))
        addr = loc.get("address")
        if isinstance(addr, dict):
            city = _s(addr.get("addressLocality")) or _s(addr.get("addressRegion"))
            c = _s(addr.get("addressCountry")) or ""
            cc = c if len(c) == 2 else ""
        elif isinstance(addr, str):
            city = addr.split(",")[-1].strip() if "," in addr else addr
    cc = cc or src.get("country", "")
    desc = _s(d.get("description")) or ""
    res = classify(name, desc, use_text=bool(src.get("use_text", False)))
    if not res and src.get("default_interest"):
        res = (src["default_interest"], f'{src["default_interest"]}_event')
    if not res:
        return None
    return Event(
        title=name, interest=res[0], sub_type=res[1], start_date=sd, end_date=ed, start_time=st,
        venue=venue, city=city or src.get("city"), country=cc, summary=desc,
        organizer=_s(d.get("organizer")), fee=_fee(d.get("offers")),
        url=_s(d.get("url")) or page_url, ticket_url=None, poster=_s(d.get("image")),
        source=f'jsonld:{src["name"]}',
    )


def _allowed(url: str, cache: Dict[str, urllib.robotparser.RobotFileParser], s) -> bool:
    host = urlparse(url)
    base = f"{host.scheme}://{host.netloc}"
    rp = cache.get(base)
    if rp is None:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = s.get(base + "/robots.txt", timeout=15)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except Exception:
            rp.parse([])
        cache[base] = rp
    return rp.can_fetch(USER_AGENT, url)


def parse_html(html: str, src: Dict[str, Any], page_url: str) -> List[Event]:
    out: List[Event] = []
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(tag.string or tag.get_text() or "")
        except (ValueError, TypeError):
            continue
        for d in _walk(data):
            if _is_event(d):
                ev = _event_from_ld(d, src, page_url)
                if ev:
                    out.append(ev)
    return out


def collect_one(src: Dict[str, Any]) -> List[Event]:
    s = session()
    robots: Dict[str, urllib.robotparser.RobotFileParser] = {}
    out: List[Event] = []
    urls = src.get("urls") or ([src["url"]] if src.get("url") else [])
    if not urls:
        raise RuntimeError("urls bos")
    ok = 0
    for u in urls:
        if not _allowed(u, robots, s):
            log.warning("robots.txt izin vermiyor: %s", u)
            continue
        r = s.get(u, timeout=25)
        r.raise_for_status()
        ok += 1
        out.extend(parse_html(r.text, src, u))
    if ok == 0:
        raise RuntimeError("hicbir sayfa okunamadi (robots.txt / ag)")
    return out
