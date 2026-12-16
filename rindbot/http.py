"""Nazik indirici: robots.txt'e uyar, siteye saniyede 1 istekten fazla atmaz, hatada geri çekilir."""
import gzip
import re
import threading
import time
from urllib import robotparser
from urllib.parse import urlsplit

import requests

from . import config

TEXTY = ("text/", "application/xml", "application/json", "application/ld+json", "application/rss", "application/atom",
         "application/xhtml", "application/x-gzip", "application/gzip", "application/octet-stream", "text/calendar")


class Resp:
    __slots__ = ("status", "text", "headers", "url")

    def __init__(self, status, text, headers, url):
        self.status, self.text, self.headers, self.url = status, text, headers, url


def _decode(content, ctype):
    m = re.search(r"charset=([\w\-]+)", ctype or "", re.I)
    for enc in ([m.group(1)] if m else []) + ["utf-8"]:
        try:
            return content.decode(enc)
        except (UnicodeDecodeError, LookupError):
            pass
    head = content[:2048].decode("ascii", "ignore")
    m = re.search(r"charset=[\"']?([\w\-]+)", head, re.I)
    if m:
        try:
            return content.decode(m.group(1), "replace")
        except LookupError:
            pass
    return content.decode("utf-8", "replace")


class Fetcher:
    def __init__(self, ua=None, delay=None, respect_robots=True):
        self.ua = (ua or config.UA).encode("ascii", "ignore").decode("ascii")   # HTTP başlıkları latin-1/ASCII olmalı
        self.delay = config.HOST_DELAY_S if delay is None else delay
        self.respect = respect_robots
        self.deadline = None
        self._tl = threading.local()
        self._hosts, self._hl = {}, threading.Lock()
        self._robots, self._rl = {}, threading.Lock()
        self.stats = {"requests": 0, "blocked_robots": 0, "errors": 0}

    # -- oturum / bekleme
    def _sess(self):
        if not hasattr(self._tl, "s"):
            s = requests.Session()
            s.headers.update({"User-Agent": self.ua, "Accept": "text/html,application/xhtml+xml,application/xml,application/json,text/calendar;q=0.9,*/*;q=0.5",
                              "Accept-Language": "en,tr;q=0.8,de;q=0.6", "Accept-Encoding": "gzip, deflate"})
            self._tl.s = s
        return self._tl.s

    def _wait(self, host, delay):
        with self._hl:
            now = time.time()
            start = max(now, self._hosts.get(host, 0.0))
            self._hosts[host] = start + delay
        if start > now:
            time.sleep(start - now)

    def _expired(self):
        return bool(self.deadline and time.time() > self.deadline)

    # -- robots.txt
    def _robots_for(self, url):
        sp = urlsplit(url)
        origin = f"{sp.scheme}://{sp.netloc}"
        with self._rl:
            if origin in self._robots:
                return self._robots[origin]
        rp, delay, sitemaps = None, self.delay, []
        r = self._raw_get(origin + "/robots.txt", sp.netloc)        # sayfalarla aynı kilit anahtarı: robots.txt de sıraya girer
        if r is not None and r.status == 200:
            rp = robotparser.RobotFileParser()
            rp.parse(r.text.splitlines())
            cd = rp.crawl_delay(self.ua) or rp.crawl_delay("*")
            if cd:
                delay = min(30.0, max(delay, float(cd)))
            sitemaps = list(rp.site_maps() or [])
            info = ("ok", rp, delay, sitemaps)
        elif r is not None and r.status < 500 and r.status != 429:
            info = ("ok", None, delay, [])            # robots.txt yok (4xx): kısıt yok
        else:
            info = ("down", None, delay, [])          # sunucu hata verdi: bu turda siteye dokunma
        with self._rl:
            self._robots[origin] = info
        return info

    def allowed(self, url):
        if not self.respect:
            return True
        state, rp, _, _ = self._robots_for(url)
        if state != "ok":
            return False
        return True if rp is None else rp.can_fetch(self.ua, url)

    def sitemaps_of(self, url):
        return self._robots_for(url)[3]

    # -- indirme
    def _raw_get(self, url, host, headers=None, tries=3, delay=None):
        for attempt in range(tries):
            if self._expired():
                return None
            self._wait(host, self.delay if delay is None else delay)
            try:
                self.stats["requests"] += 1
                r = self._sess().get(url, headers=headers or {}, timeout=config.REQ_TIMEOUT, stream=True, allow_redirects=True)
                ctype = r.headers.get("Content-Type", "")
                status = r.status_code
                if status in (429, 500, 502, 503, 504) and attempt < tries - 1:
                    ra = r.headers.get("Retry-After", "")
                    r.close()
                    time.sleep(min(60, float(ra) if ra.isdigit() else 4 * 2 ** attempt))
                    continue
                if status == 304 or not any(ctype.lower().startswith(t) for t in TEXTY) and ctype:
                    r.close()
                    return Resp(status, "", dict(r.headers), r.url)
                buf, n = [], 0
                for chunk in r.iter_content(65536):
                    buf.append(chunk)
                    n += len(chunk)
                    if n > config.MAX_BYTES:
                        break
                r.close()
                content = b"".join(buf)
                if content[:2] == b"\x1f\x8b":
                    try:
                        content = gzip.decompress(content)
                    except Exception:
                        pass
                return Resp(status, _decode(content, ctype) if status < 400 else "", dict(r.headers), r.url)
            except requests.RequestException:
                self.stats["errors"] += 1
                if attempt < tries - 1:
                    time.sleep(2 * 2 ** attempt)
        return None

    def get_browserless(self, url, delay=None):
        """Browserless /content API kullanarak JS destekli veya korumalı sayfayı indirir."""
        if self._expired() or not config.BROWSERLESS_TOKEN:
            return None
        sp = urlsplit(url)
        self._wait(sp.netloc, self.delay if delay is None else delay)
        try:
            self.stats["requests"] += 1
            endpoint = f"{config.BROWSERLESS_ENDPOINT}?token={config.BROWSERLESS_TOKEN}"
            payload = {"url": url}
            r = self._sess().post(endpoint, json=payload, timeout=config.REQ_TIMEOUT)
            if r.status_code == 200 and r.text:
                return Resp(200, r.text, dict(r.headers), url)
        except Exception:
            self.stats["errors"] += 1
        return None

    def get(self, url, headers=None, delay=None, use_browserless=False):
        """Robots izin veriyorsa indirir. Yasaksa/ulaşılamıyorsa None."""
        if self._expired():
            return None
        sp = urlsplit(url)
        if sp.scheme not in ("http", "https"):
            return None
        state, rp, rdelay, _ = self._robots_for(url)
        if self.respect:
            if state != "ok" or (rp is not None and not rp.can_fetch(self.ua, url)):
                self.stats["blocked_robots"] += 1
                return None
        if use_browserless:
            res = self.get_browserless(url, delay=max(delay or 0.0, rdelay))
            if res:
                return res
        res = self._raw_get(url, sp.netloc, headers, delay=max(delay or 0.0, rdelay))
        if res is None or res.status in (403, 429, 503) or (res.status == 200 and not res.text):
            b_res = self.get_browserless(url, delay=max(delay or 0.0, rdelay))
            if b_res:
                return b_res
        return res
