"""Düz yazıdan tarih aralığı çıkarma: '3-11 Ekim 2026', '18 - 19 - 20 Eylül', 'October 3-5, 2026', '3.-5. Oktober', '26.09.2026'.
Diller: tr, en, de, fr, es, it, ru. Yıl yoksa bugünden sonraki ilk uygun yıl seçilir."""
import re
from datetime import date, timedelta

from .classify import fold

_M = {
    1: "ocak january jan januar janvier enero gennaio января", 2: "subat february feb februar fevrier febrero febbraio февраля",
    3: "mart march mar marz mars marzo марта", 4: "nisan april apr avril abril aprile апреля", 5: "mayis may mai mayo maggio мая",
    6: "haziran june jun juni juin junio giugno июня", 7: "temmuz july jul juli juillet julio luglio июля",
    8: "agustos august aug aout agosto августа", 9: "eylul september sept sep septembre septiembre setiembre settembre сентября",
    10: "ekim october oct oktober octobre octubre ottobre октября", 11: "kasim november nov novembre noviembre ноября",
    12: "aralik december dec dezember decembre diciembre dicembre декабря",
}
MONTH = {fold(w): n for n, ws in _M.items() for w in ws.split()}
_MRX = "(" + "|".join(sorted(map(re.escape, MONTH), key=len, reverse=True)) + r")(?![^\W\d_]{3})"     # ay adı (ek almış hâli: ekim'de)
_SEP = r"\s*(?:[-–—/&,]|\s(?:al|bis|au|to|ve|und|et|y|e)\s)\s*"          # 24 al 27 settembre / vom 3 bis 5 Oktober / du 3 au 5 octobre
_NUM = r"(?<![\d.])(\d{1,2})(?!\d)(?:st|nd|rd|th)?\.?"
PATTERNS = [
    ("dmy_range", re.compile(r"(?<!\d)(\d{1,2})[./](\d{1,2})[./](\d{4})\s*[-–—]\s*(\d{1,2})[./](\d{1,2})[./](\d{4})")),
    ("dmy", re.compile(r"(?<!\d)(\d{1,2})[./](\d{1,2})[./](\d{4})(?!\d)")),
    ("iso", re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")),
    ("cross", re.compile(_NUM + r"(?:\s+de)?\s*" + _MRX + r"\s*[-–—]\s*" + _NUM + r"(?:\s+de)?\s*" + _MRX + r"(?:,?\s*(\d{4}))?")),
    ("range", re.compile(r"(" + _NUM + r"(?:" + _SEP + _NUM + r")*)(?:\s+de)?\s*" + _MRX + r"(?:,?\s*(?:de\s+)?(\d{4}))?")),
    ("en", re.compile(_MRX + r"\s+(\d{1,2})(?!\d)(?:st|nd|rd|th)?(?:\s*[-–—]\s*(\d{1,2})(?!\d)(?:st|nd|rd|th)?)?(?:,?\s*(\d{4}))?")),
]


def _mk(y, m, d):
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def _year_for(m, d, today):
    for y in (today.year, today.year + 1):
        c = _mk(y, m, d)
        if c and c >= today - timedelta(days=7):
            return y
    return today.year + 1


def find_all(text, today):
    """-> [(pozisyon, başlangıç, bitiş, yıl_açık_mı)] metindeki sıraya göre."""
    t = fold(text)
    out = []
    for name, rx in PATTERNS:
        for m in rx.finditer(t):
            g = m.groups()
            try:
                if name == "dmy_range":
                    s, e, explicit = _mk(g[2], g[1], g[0]), _mk(g[5], g[4], g[3]), True
                elif name == "dmy":
                    s = e = _mk(g[2], g[1], g[0]); explicit = True
                elif name == "iso":
                    s = e = _mk(g[0], g[1], g[2]); explicit = True
                elif name == "cross":
                    d1, m1, d2, m2, y = g[0], MONTH[g[1]], g[2], MONTH[g[3]], g[4]
                    y1 = int(y) if y else _year_for(m1, d1, today)
                    y2 = int(y) if y else y1 + (1 if m2 < m1 else 0)
                    s, e, explicit = _mk(y1, m1, d1), _mk(y2, m2, d2), bool(y)
                elif name == "range":
                    nums = [int(x) for x in re.findall(r"\d{1,2}", g[0])]
                    mo = MONTH[g[-2]]; y = g[-1]
                    yy = int(y) if y else _year_for(mo, nums[0], today)
                    s, e, explicit = _mk(yy, mo, nums[0]), _mk(yy, mo, nums[-1]), bool(y)
                else:   # en: Month D[-D][, YYYY]
                    mo = MONTH[g[0]]; d1 = g[1]; d2 = g[2] or g[1]; y = g[3]
                    yy = int(y) if y else _year_for(mo, d1, today)
                    s, e, explicit = _mk(yy, mo, d1), _mk(yy, mo, d2), bool(y)
            except (KeyError, ValueError):
                continue
            if s and e and 2000 <= s.year <= 2100:
                if e < s:
                    e = s
                out.append((m.start(), s, e, explicit))
    out.sort(key=lambda x: x[0])
    return out


def extract_dates(text, today, max_ahead=540):
    """Metindeki İLK gelecek tarih aralığı -> ('YYYY-MM-DD', 'YYYY-MM-DD') ya da None. Geçmişte kalanlar atlanır."""
    far = today + timedelta(days=max_ahead)
    for _, s, e, _x in find_all(text, today):
        if e >= today and s <= far and (e - s).days <= 60:
            return s.isoformat(), e.isoformat()
    return None
