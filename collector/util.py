"""Ortak yardimcilar: metin temizleme, tarih ayristirma, HTTP oturumu."""
from __future__ import annotations

import hashlib
import html as _html
import re
import unicodedata
from datetime import date, datetime
from typing import Optional, Tuple

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

USER_AGENT = "EtkinlikToplamaBot/1.0 (+https://github.com/ziyaarslanturk/Etkinliktoplama)"

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def strip_html(s: Optional[str]) -> str:
    """HTML etiketlerini ve varliklarini temizleyip tek satira indirir."""
    if not s:
        return ""
    s = _TAG.sub(" ", str(s))
    s = _html.unescape(s)
    return _WS.sub(" ", s).strip()


def cut(s: str, n: int) -> str:
    """Metni kelime sinirinda en fazla n karaktere keser."""
    s = s.strip()
    if len(s) <= n:
        return s
    t = s[: n - 1].rsplit(" ", 1)[0].rstrip(" ,;:.-")
    return (t or s[: n - 1]) + "\u2026"


def fold(s: Optional[str]) -> str:
    """Kucuk harf + aksansiz (Turkce i/I, almanca ss dahil) - anahtar kelime eslestirme ve tekillestirme icin."""
    if not s:
        return ""
    s = str(s).replace("\u0130", "i").replace("I", "i").replace("\u0131", "i").lower()
    s = s.replace("\u00df", "ss")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return _WS.sub(" ", s).strip()


def norm_key(s: Optional[str]) -> str:
    """Tekillestirme anahtari: aksansiz, yalnizca harf/rakam."""
    return re.sub(r"[^a-z0-9]+", "", fold(s))


def sha(s: str, n: int = 16) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:n]


_DT = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?(.*)$")


def parse_wall(s: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """
    ISO tarih/saat -> (YYYY-MM-DD, HH:MM | None). Saat, kaynakta YAZILDIGI GIBI (duvar saati) alinir;
    uygulama da etkinlik saatini bu sekilde gosterir. 'Z' (UTC) ile bitenlerde yerel saat bilinemedigi icin saat atilir.
    """
    if not s:
        return None, None
    m = _DT.match(str(s).strip())
    if not m:
        return None, None
    y, mo, d, hh, mm, rest = m.groups()
    try:
        date(int(y), int(mo), int(d))
    except ValueError:
        return None, None
    if hh is None or rest.strip().upper().endswith("Z"):
        return f"{y}-{mo}-{d}", None
    return f"{y}-{mo}-{d}", f"{hh}:{mm}"


def to_date(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en,tr;q=0.8"})
    retry = Retry(total=3, backoff_factor=1.0, status_forcelist=(429, 500, 502, 503, 504), allowed_methods=("GET",))
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    return s


def https_only(u: Optional[str]) -> Optional[str]:
    """Uygulama yalnizca http(s) baglantilari acar; afis gorselleri icin https zorunlu tutulur."""
    if not u:
        return None
    u = str(u).strip()
    return u if u.lower().startswith(("http://", "https://")) else None
