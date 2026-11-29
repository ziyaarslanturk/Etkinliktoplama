import json
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

TARGET_URL = os.getenv("TARGET_URL", "https://www.ukkf.org/etkinlikler/")
FALLBACK_URL = "https://www.ukkf.org/category/etkinlikler/"
OUTPUT_PATH = Path("docs/events.json")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    )
}

POST_URL_RE = re.compile(r"^https?://(?:www\.)?ukkf\.org/(\d{4})/(\d{2})/(\d{2})/[^/]+/?$")

MONTHS_TR = {
    "ocak": 1,
    "subat": 2,
    "şubat": 2,
    "mart": 3,
    "nisan": 4,
    "mayis": 5,
    "mayıs": 5,
    "haziran": 6,
    "temmuz": 7,
    "agustos": 8,
    "ağustos": 8,
    "eylul": 9,
    "eylül": 9,
    "ekim": 10,
    "kasim": 11,
    "kasım": 11,
    "aralik": 12,
    "aralık": 12,
}

# Örnek: "18-19 NİSAN 2026", "3-11 Ekim 2026", "27 Eylül 2026", "22-26 TEMMUZ"
DATE_RE = re.compile(
    r"\b(\d{1,2})(?:\s*[-–]\s*(\d{1,2}))?\s+"
    r"(ocak|subat|şubat|mart|nisan|mayis|mayıs|haziran|temmuz|agustos|ağustos|eylul|eylül|ekim|kasim|kasım|aralik|aralık)"
    r"(?:\s+(\d{4}))?\b",
    re.IGNORECASE,
)


def tr_lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def extract_event_dates(text: str, default_year: int) -> tuple[date | None, date | None]:
    """Metin içindeki ilk Türkçe etkinlik tarihini (başlangıç, bitiş) olarak döndürür."""
    normalized = tr_lower(text)
    match = DATE_RE.search(normalized)
    if not match:
        return None, None

    start_day = int(match.group(1))
    end_day = int(match.group(2)) if match.group(2) else start_day
    month = MONTHS_TR[match.group(3)]
    year = int(match.group(4)) if match.group(4) else default_year

    try:
        start_dt = date(year, month, start_day)
        end_dt = date(year, month, end_day)
        if end_dt < start_dt:
            end_dt = start_dt
        return start_dt, end_dt
    except ValueError:
        return None, None


def extract_post_links(html: str, base_url: str) -> list[str]:
    """Liste sayfasından benzersiz UKKF yazı linklerini toplar."""
    soup = BeautifulSoup(html, "html.parser")
    seen: set[str] = set()
    links: list[str] = []

    for a in soup.find_all("a", href=True):
        full_url = urljoin(base_url, a["href"].strip()).split("#")[0].split("?")[0]
        if POST_URL_RE.match(full_url) and full_url not in seen:
            seen.add(full_url)
            links.append(full_url)

    return links


def parse_event_page(url: str, html: str) -> dict | None:
    """Tek bir etkinlik detay sayfasını ayrıştırır."""
    soup = BeautifulSoup(html, "html.parser")

    h1 = soup.find("h1")
    og_title = soup.find("meta", property="og:title")
    title = (
        h1.get_text(" ", strip=True)
        if h1
        else (og_title["content"].strip() if og_title and og_title.get("content") else "")
    )
    if not title:
        return None

    og_image = soup.find("meta", property="og:image")
    image = og_image["content"].strip() if og_image and og_image.get("content") else ""

    content_area = soup.find("article") or soup.find("main") or soup.body
    paragraphs = [p.get_text(" ", strip=True) for p in content_area.find_all("p")] if content_area else []
    body_text = "\n".join(p for p in paragraphs if p)
    excerpt = paragraphs[0][:300] if paragraphs else ""

    url_match = POST_URL_RE.match(url)
    default_year = int(url_match.group(1)) if url_match else date.today().year

    # Önce başlıkta, yoksa gövde metninde tarih ara
    start_dt, end_dt = extract_event_dates(title, default_year)
    if not start_dt:
        start_dt, end_dt = extract_event_dates(body_text, default_year)

    return {
        "title": title,
        "url": url,
        "start_date": start_dt.isoformat() if start_dt else None,
        "end_date": end_dt.isoformat() if end_dt else None,
        "image": image,
        "excerpt": excerpt,
        "source": "ukkf",
    }


def collect_events(today: date | None = None) -> list[dict]:
    today = today or date.today()
    session = requests.Session()
    session.headers.update(HEADERS)

    links: list[str] = []
    for url in (TARGET_URL, FALLBACK_URL):
        try:
            resp = session.get(url, timeout=20)
            resp.raise_for_status()
            links = extract_post_links(resp.text, url)
            if links:
                break
        except requests.RequestException as exc:
            print(f"Liste alınamadı ({url}): {exc}")

    events: list[dict] = []
    for link in links:
        try:
            resp = session.get(link, timeout=20)
            resp.raise_for_status()
            item = parse_event_page(link, resp.text)
            if not item:
                continue

            # Bitiş tarihi belliyse ve bugünden eskiyse ele
            if item["end_date"] and date.fromisoformat(item["end_date"]) < today:
                continue

            events.append(item)
        except requests.RequestException as exc:
            print(f"Detay alınamadı ({link}): {exc}")

    # Tarihe göre sırala (tarihi olmayanlar sona gider)
    events.sort(key=lambda e: e["start_date"] or "9999-12-31")
    return events


def main() -> int:
    events = collect_events()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "source": TARGET_URL,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(events),
        "events": events,
    }

    OUTPUT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"{len(events)} güncel etkinlik kaydedildi -> {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
