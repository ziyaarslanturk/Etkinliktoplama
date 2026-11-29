"""
Serbest Turkce metinden etkinlik tarihi cikarir.
Desteklenen bicimler (buyuk/kucuk harf, Turkce harf fark etmez):
  "10 Mayis 2026"            "3-11 Ekim 2026"          "18 - 19 - 20 Eylul (Cuma, Cumartesi, Pazar)"
  "25 Haziran-5 Temmuz 2026" "31 Ekim - 3 Kasim"       "22-26 TEMMUZ"
Yil yazilmamissa yazi (yayin) tarihine gore cikarilir: etkinlik yayin tarihinden cok once gorunuyorsa gelecek yila atanir.
Yayin tarihi satiri ("27 Eylul 2026") etkinlik tarihi sanilmasin diye cagiran taraf once o satirlari atar (bkz. strip_date_only_lines).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import List, Optional

from .util import fold

MONTHS = {"ocak": 1, "subat": 2, "mart": 3, "nisan": 4, "mayis": 5, "haziran": 6, "temmuz": 7,
          "agustos": 8, "eylul": 9, "ekim": 10, "kasim": 11, "aralik": 12}
_M = "|".join(MONTHS)
_SEP = r"[-\u2013\u2014/,]"
_GROUP = rf"\d{{1,2}}(?:\s*(?:{_M}))?(?:\s*{_SEP}\s*\d{{1,2}}(?:\s*(?:{_M}))?)*"
SPAN_RX = re.compile(rf"(?<![\d.:])({_GROUP})\s*({_M})\b(?:\s*,?\s*(\d{{4}}))?")
_TOK = re.compile(rf"(\d{{1,2}})\s*({_M})?")
DATE_ONLY = re.compile(rf"^\s*\d{{1,2}}\s*({_M})\s*\d{{4}}\s*$")


@dataclass
class Span:
    start: date
    end: Optional[date]     # tek gun ise None
    pos: int                # metindeki konum (siralama icin)


def strip_date_only_lines(lines: List[str]) -> List[str]:
    """Yalnizca bir tarihten olusan satirlari (yazinin yayin tarihi) atar."""
    return [l for l in lines if not DATE_ONLY.match(fold(l))]


def _mk(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def find_spans(text: str, ref: date) -> List[Span]:
    """[text] icindeki tum tarih aralarini bulur. [ref]: yazinin yayin tarihi (yilsiz tarihler icin baglam)."""
    f = fold(text)
    out: List[Span] = []
    for m in SPAN_RX.finditer(f):
        group, tail_month, year = m.group(1), MONTHS[m.group(2)], m.group(3)
        toks = [[int(d), MONTHS[mo] if mo else None] for d, mo in _TOK.findall(group)]
        if not toks or any(not (1 <= t[0] <= 31) for t in toks):
            continue
        cur = tail_month                       # ay yazilmamis gunler, sagdaki ilk ayi alir
        for t in reversed(toks):
            if t[1]:
                cur = t[1]
            t[1] = cur
        first, last = toks[0], toks[-1]
        if year:
            y = int(year)
            sy = y - 1 if first[1] > last[1] else y     # "25 Aralik - 3 Ocak 2027"
            start, end = _mk(sy, first[1], first[0]), _mk(y, last[1], last[0])
        else:
            y = ref.year
            start = _mk(y, first[1], first[0])
            if start and start < ref - timedelta(days=60):   # yayindan cok once gorunuyorsa: gelecek yil
                y += 1
                start = _mk(y, first[1], first[0])
            end = _mk(y + (1 if last[1] < first[1] else 0), last[1], last[0])
        if not start:
            continue
        if end and end <= start:
            end = None
        out.append(Span(start, end, m.start()))
    return out


def pick_span(title: str, lines: List[str], ref: date) -> Optional[Span]:
    """
    Etkinlik tarihini secer: 1) baslikta yazan, 2) "Tarih:" etiketli satir, 3) govdedeki ilk tarih.
    [lines]: yayin tarihi satirlari atilmis govde satirlari.
    """
    s = find_spans(title, ref)
    if s:
        return s[0]
    for i, l in enumerate(lines):
        fl = fold(l)
        if re.match(r"^\W*(tarih|zaman|gun|tarihler)\w*\s*[:\uff1a]", fl):
            seg = " ".join(lines[i:i + 2])
            seg = seg.split(":", 1)[1] if ":" in seg else seg
            s = find_spans(seg, ref)
            if s:
                return s[0]
    body = " \n".join(lines[:25])
    s = find_spans(body, ref)
    return s[0] if s else None


def find_time(lines: List[str]) -> Optional[str]:
    """"saat 11:00" / "Saat 18.30" bicimindeki ilk saat (yalnizca 'saat' kelimesiyle yazilmissa)."""
    for l in lines[:25]:
        m = re.search(r"\bsaat\s*(\d{1,2})[:.](\d{2})\b", fold(l))
        if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
            return f"{int(m.group(1)):02d}:{m.group(2)}"
    return None
