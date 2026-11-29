"""Uygulamanin (RindRepo.fromPipeline) okudugu etkinlik semasi."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Optional

from .classify import INTERESTS
from .util import cut, https_only, norm_key, sha, strip_html, to_date


@dataclass
class Event:
    title: str
    interest: str
    sub_type: str
    start_date: str                      # YYYY-MM-DD (yerel / duvar tarihi)
    source: str                          # ornek: ticketmaster, jsonld:ad, ics:ad, manual
    end_date: Optional[str] = None
    start_time: Optional[str] = None     # HH:MM, bilinmiyorsa None (uygulama saati gostermez)
    timezone: Optional[str] = None
    venue: Optional[str] = None
    city: Optional[str] = None
    country: str = ""                    # 2 harfli ISO kodu
    summary: str = ""
    organizer: Optional[str] = None
    fee: Optional[str] = None
    url: Optional[str] = None
    ticket_url: Optional[str] = None
    poster: Optional[str] = None
    seen: str = ""                       # son gorulme tarihi (YYYY-MM-DD)

    def normalize(self) -> "Event":
        self.title = cut(strip_html(self.title), 140)
        self.summary = cut(strip_html(self.summary), 400)
        self.venue = cut(strip_html(self.venue), 100) or None if self.venue else None
        self.city = cut(strip_html(self.city), 80) or None if self.city else None
        self.organizer = cut(strip_html(self.organizer), 100) or None if self.organizer else None
        self.fee = cut(strip_html(self.fee), 80) or None if self.fee else None
        self.country = (self.country or "").strip().upper()
        if len(self.country) != 2 or not self.country.isalpha():
            self.country = ""
        self.url = https_only(self.url)
        self.ticket_url = https_only(self.ticket_url)
        self.poster = https_only(self.poster)
        if self.end_date and self.end_date < self.start_date:
            self.end_date = None
        if self.end_date == self.start_date:
            self.end_date = None
        return self

    def valid(self) -> bool:
        if len(self.title) < 3 or self.interest not in INTERESTS:
            return False
        try:
            to_date(self.start_date)
            if self.end_date:
                to_date(self.end_date)
        except ValueError:
            return False
        return True

    def last_day(self) -> date:
        return to_date(self.end_date or self.start_date)

    @property
    def key(self) -> str:
        """Kaynaklar arasi tekillestirme anahtari (ayni baslik + gun + ulke)."""
        return f"{norm_key(self.title)}|{self.start_date}|{self.country}"

    @property
    def id(self) -> str:
        return sha(self.key)

    def to_json(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "classification": {"interest": self.interest, "sub_type": self.sub_type},
            "schedule": {
                "start_date": self.start_date,
                "end_date": self.end_date,
                "start_time": self.start_time,
                "timezone": self.timezone,
            },
            "location": {"venue_name": self.venue, "city": self.city, "country_code": self.country or None},
            "details": {"summary": self.summary or None, "organizer": self.organizer, "entry_fee": self.fee},
            "links": {"official_url": self.url, "ticket_or_register_url": self.ticket_url},
            "poster_url": self.poster,
            "source": self.source,
            "last_seen": self.seen,
        }
