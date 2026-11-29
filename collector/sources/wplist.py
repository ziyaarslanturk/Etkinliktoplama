"""
WordPress "haber / etkinlik" listesi kazici (ornek: https://www.ukkf.org/etkinlikler/).
Bu sitelerde listedeki tarih YAYIN tarihidir; etkinlik tarihi yazinin icindedir ("Tarih: 3-11 Ekim 2026").
Calisma sekli: liste sayfasindaki yazi adresleri (/YYYY/AA/GG/baslik/) bulunur -> yakin tarihli yazilar tek tek acilir ->
baslik / etiketli satirlar (Tarih, Konum, Konaklama, Ucret) / gorsel okunur -> tarih cikarilir -> gecmis olanlar atilir.
CSS sinifina baglanmaz (tema degisse de calisir); robots.txt'e uyulur; istekler arasinda bekler.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from .. import trdates
from ..classify import classify
from ..model import Event
from ..util import cut, fold, session
from .jsonld import _allowed

log = logging.getLogger("wplist")
PERMALINK = re.compile(r"^/(\d{4})/(\d{2})/(\d{2})/[^/?#]+/?$")
DEFAULT_EXCLUDE = ["genel kurul", "toplanti ilani", "kareler", "sona erdi"]
_ACR = re.compile(r"^(?:[A-Z\u00c7\u011e\u0130\u00d6\u015e\u00dc]\.){2,}$")


def tr_title(s: str) -> str:
    """TAMAMI BUYUK HARF basligi Turkce kurallarla 'Baslik Bicimine' cevirir; karisik harfli baslik aynen kalir."""
    s = s.strip()
    if not s or s != s.upper() or s == s.lower():
        return s
    def low(w): return w.replace("I", "\u0131").replace("\u0130", "i").lower()
    def up1(w):
        if not w:
            return w
        c = w[0]
        c = "\u0130" if c == "i" else "I" if c == "\u0131" else c.upper()
        return c + w[1:]
    words = []
    for i, w in enumerate(s.split(" ")):
        if i > 0 and w.lower() in ("ve", "ile", "de", "da", "ki"):    # baglaclar kucuk kalir
            words.append(w.lower())
            continue
        if _ACR.match(w):
            words.append(w)
            continue
        parts = re.split(r"(['\u2019])", w)      # kesme isaretinden sonrasi kucuk: Gaziantep'te
        words.append(up1(low(parts[0])) + "".join(low(p) for p in parts[1:]))
    return " ".join(words)


def _lines(soup: BeautifulSoup) -> List[str]:
    return [re.sub(r"\s+", " ", l.replace("\u200b", "")).strip() for l in soup.get_text("\n").split("\n") if l.strip(" \u200b\xa0")]


def _body_lines(all_lines: List[str], title: str) -> List[str]:
    """Baslik satirindan alt bilgideki 'Adres' basligina kadar olan govde (menu ve alt bilgi disarida kalir)."""
    ft = fold(title)
    start = 0
    for i, l in enumerate(all_lines):
        if fold(l) == ft:
            start = i + 1
            break
    out: List[str] = []
    for l in all_lines[start:]:
        if fold(l) in ("adres", "iletisim bilgileri"):
            break
        out.append(l)
    return trdates.strip_date_only_lines(out)


def _labeled(lines: List[str], *names: str) -> Optional[str]:
    """'Konum: Menemen Golpark' -> 'Menemen Golpark'. Deger bossa (alt liste) sonraki 2 satir birlestirilir."""
    rx = re.compile(r"^\W*(?:" + "|".join(names) + r")\w*\s*[:\uff1a]", re.I)
    for i, l in enumerate(lines):
        if rx.match(fold(l)):
            val = re.split(r"[:\uff1a]", l, maxsplit=1)[1].strip()
            if not val:
                nxt = [x for x in lines[i + 1:i + 3] if not re.match(r"^\W*[\w ]{2,20}\s*:\s*$", x)]
                val = "; ".join(nxt)
            return val or None
    return None


def _image(soup: BeautifulSoup, base: str) -> Optional[str]:
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or ""
        if "/wp-content/uploads/" in src and not re.search(r"logo|icon|banner", src, re.I):
            return urljoin(base, src)
    og = soup.find("meta", attrs={"property": "og:image"})
    return urljoin(base, og["content"]) if og and og.get("content") else None


def parse_post(html: str, url: str, post_date: date, src: Dict[str, Any], today: date) -> Optional[Event]:
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    title = (h1.get_text(" ", strip=True) if h1 else "") or (soup.title.get_text(strip=True).split(" \u2013 ")[0] if soup.title else "")
    if not title:
        return None
    ftitle = fold(title)
    if any(w in ftitle for w in (fold(x) for x in src.get("exclude_title_words", DEFAULT_EXCLUDE))):
        return None
    body = _body_lines(_lines(soup), title)
    span = trdates.pick_span(title, body, post_date)
    if not span:
        return None
    last = span.end or span.start
    if last < today:
        return None                                  # gecmis etkinlik
    text = " ".join(body[:12])
    res = classify(title, text, use_text=True)
    if not res and src.get("default_interest"):
        res = (src["default_interest"], f'{src["default_interest"]}_event')
    if not res:
        return None
    cc = src.get("country", "")
    probe = fold(title + " " + text[:400])
    for kw, code in (src.get("country_hints") or {}).items():
        if fold(kw) in probe:
            cc = code
            break
    paras = [l for l in body if len(l) >= 25 and not re.match(r"^\W*[\w ]{2,25}:", l)]
    return Event(
        title=tr_title(title), interest=res[0], sub_type=res[1],
        start_date=span.start.isoformat(), end_date=span.end.isoformat() if span.end else None,
        start_time=trdates.find_time(body), timezone=src.get("timezone"),
        venue=_labeled(body, "konum", "yer", "konaklama", "mekan", "adres"), city=src.get("city"), country=cc,
        summary=" ".join(paras[:2]), organizer=src.get("organizer"),
        fee=_labeled(body, "katilim ucreti", "ucret", "bilet"), url=url, ticket_url=None,
        poster=_image(soup, url), source=f'wplist:{src["name"]}',
    )


def post_links(html: str, base: str) -> List[Tuple[str, date]]:
    """Liste sayfasindaki yazi baglantilari (WordPress kalici adresi /YYYY/AA/GG/yazi/), en yeniden eskiye, tekil."""
    host = urlparse(base).netloc
    seen, out = set(), []
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        u = urljoin(base, a["href"]).split("#")[0]
        p = urlparse(u)
        m = PERMALINK.match(p.path)
        if p.netloc != host or not m or u in seen:
            continue
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        seen.add(u)
        out.append((u, d))
    out.sort(key=lambda x: x[1], reverse=True)
    return out


def collect_one(src: Dict[str, Any], today: date) -> List[Event]:
    s = session()
    robots: Dict[str, Any] = {}
    listing = src["url"]
    if not _allowed(listing, robots, s):
        raise RuntimeError(f"robots.txt izin vermiyor: {listing}")
    r = s.get(listing, timeout=25)
    r.raise_for_status()
    window = today - timedelta(days=int(src.get("max_age_days", 240)))
    links = [(u, d) for u, d in post_links(r.text, listing) if d >= window][: int(src.get("max_posts", 40))]
    out: List[Event] = []
    for u, d in links:
        if not _allowed(u, robots, s):
            continue
        try:
            pr = s.get(u, timeout=25)
            pr.raise_for_status()
            ev = parse_post(pr.text, u, d, src, today)
            if ev:
                out.append(ev)
        except Exception as e:      # tek yazi hatasi butun kaynagi dusurmesin
            log.warning("%s okunamadi: %s", u, e)
        time.sleep(float(src.get("delay", 0.6)))
    return out
