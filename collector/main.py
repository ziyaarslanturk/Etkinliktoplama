import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

TARGET_URL = os.getenv("TARGET_URL", "https://www.ukkf.org/etkinlikler/")
OUTPUT_PATH = Path("docs/etkinlikler.json")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    )
}


def scrape_ukkf_events(url: str) -> list[dict]:
    response = requests.get(url, headers=HEADERS, timeout=20)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    events = []

    # WordPress etkinlik/yazı kartlarını tara
    articles = soup.find_all("article")
    for article in articles:
        title_tag = article.find(["h2", "h3", "h4"])
        link_tag = title_tag.find("a") if title_tag else article.find("a", href=True)
        if not link_tag:
            continue

        title = link_tag.get_text(strip=True)
        link = link_tag.get("href", "").strip()

        date_tag = article.find("time") or article.find(class_=lambda c: c and "date" in c.lower())
        date_text = date_tag.get_text(strip=True) if date_tag else ""

        excerpt_tag = article.find("p")
        excerpt = excerpt_tag.get_text(strip=True) if excerpt_tag else ""

        img_tag = article.find("img")
        image = img_tag.get("src", "").strip() if img_tag else ""

        events.append({
            "title": title,
            "date": date_text,
            "url": link,
            "excerpt": excerpt,
            "image": image,
        })

    return events


def main() -> None:
    events = scrape_ukkf_events(TARGET_URL)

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
    print(f"{len(events)} etkinlik kaydedildi -> {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
