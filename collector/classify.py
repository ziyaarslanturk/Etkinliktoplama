"""
Etkinligi uygulamanin Rind kategorilerine ayirir:
  camping | caravan | outdoor_sports | music_nature
Hicbirine uymayan etkinlik (ornek genel bir tarim fuari) None doner ve ALINMAZ.
Oncelik: caravan > camping > outdoor_sports > music_nature.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

from .util import fold

INTERESTS = ("camping", "caravan", "outdoor_sports", "music_nature")


def _rx(*words: str) -> "re.Pattern[str]":
    return re.compile(r"\b(?:" + "|".join(words) + r")\b")


# Hepsi fold() edilmis (aksansiz, kucuk harf) metin uzerinde calisir.
CARAVAN = _rx("caravan\\w*", "karavan\\w*", "wohnmobil\\w*", "wohnwagen\\w*", "reisemobil\\w*", "campervan\\w*",
              "camper van\\w*", "motorhome\\w*", "motor home\\w*", "rv show", "camping[- ]car\\w*", "autocaravana\\w*", "caravaning")
CAMPING = _rx("camping\\w*", "campsite\\w*", "campground\\w*", "glamping", "campfire", "zelten", "campingplatz\\w*",
              "kamp", "kampi", "kampta", "kamplari", "kampinda", "kampina", "kamp alani\\w*", "kamp festivali\\w*", "bivouac", "bivak\\w*")
OUTDOOR = _rx(
    "hiking", "hike", "hikes", "trekking", "trek", "yuruyus\\w*", "doga yuruyus\\w*", "wandern", "wanderung\\w*", "backpacking",
    "dagcilik", "tirmanis\\w*", "climbing", "bouldering", "via ferrata", "orienteering", "oryantiring",
    "trail run\\w*", "ultra trail", "patika kosu\\w*", "ultramarathon", "ultra maraton\\w*",
    "rafting", "kayak\\w*", "canoe\\w*", "kano\\w*", "paddle\\w*", "stand up paddle", "sup",
    "mountain bike", "mtb", "bisiklet turu\\w*", "bikepacking", "gravel",
    "fishing", "angling", "angeln", "fliegenfischen", "balikcilik", "balik tutma\\w*", "balik av\\w*", "olta", "spearfishing", "sportfischen",
    "paragliding", "yamac parasutu\\w*", "survival", "bushcraft", "hayatta kalma",
    "doga sporlari", "doga etkinlik\\w*", "outdoor", "snowshoe\\w*", "kar ayakkabi\\w*", "ski touring", "dalis\\w*",
)
MUSIC = _rx("festival\\w*", "festivali\\w*", "concert\\w*", "konser\\w*", "open[- ]air", "openair", "live music", "canli muzik",
            "muzik festivali\\w*", "music festival\\w*")

FAIR = _rx("fuar\\w*", "fair", "expo", "messe", "salon", "show", "exhibition", "sergi\\w*", "ausstellung\\w*", "salone", "trade show")
MEET = _rx("treffen", "bulusma\\w*", "meetup", "meeting", "rally\\w*", "gathering", "senlik\\w*", "toplanti\\w*")
FESTIVAL = _rx("festival\\w*", "festivali\\w*", "senlik\\w*")


def classify(title: str, text: str = "", hint: str = "", use_text: bool = False) -> Optional[Tuple[str, str]]:
    """
    (interest, sub_type) veya None.
    - Varsayilan: YALNIZCA baslik taranir (aciklamadaki "kamp alani var" gibi gecen kelimeler yanlis kategori uretmesin).
    - [use_text]=True: baslikta bulunamazsa aciklama da taranir (ozenle secilmis kaynaklar icin).
    - [hint]="music": kaynak zaten muzik etkinligi diyorsa (Ticketmaster 'Music' segmenti) muzik kategorisi verilir.
    """
    t = fold(title)
    full = fold(f"{title} {text}") if use_text else t

    if CARAVAN.search(full):
        if FAIR.search(full):
            return "caravan", "caravan_expo"
        if MEET.search(t):
            return "caravan", "caravan_meetup"
        return "caravan", "caravan_event"
    if CAMPING.search(full):
        if FESTIVAL.search(full):
            return "camping", "camping_festival"
        if FAIR.search(full):
            return "camping", "camping_expo"
        return "camping", "camping_event"
    if OUTDOOR.search(full):
        return "outdoor_sports", _outdoor_sub(full)
    if MUSIC.search(t) or hint == "music":
        if re.search(r"\bopen[- ]?air\b", full):
            return "music_nature", "open_air_concert"
        if FESTIVAL.search(full):
            return "music_nature", "music_festival"
        return "music_nature", "concert"
    return None


def _outdoor_sub(full: str) -> str:
    def has(*w):
        return _rx(*w).search(full) is not None
    if has("fishing", "angling", "angeln", "fliegenfischen", "balikcilik", "balik tutma\\w*", "balik av\\w*", "olta", "spearfishing", "sportfischen"):
        return "fishing_expo" if FAIR.search(full) else "fishing_event"
    if has("trail run\\w*", "ultra trail", "patika kosu\\w*", "ultramarathon", "ultra maraton\\w*"):
        return "trail_run"
    if has("climbing", "bouldering", "via ferrata", "tirmanis\\w*", "dagcilik"):
        return "climbing_event"
    if has("rafting", "kayak\\w*", "canoe\\w*", "kano\\w*", "paddle\\w*", "stand up paddle", "sup"):
        return "water_sports"
    if has("mountain bike", "mtb", "bisiklet turu\\w*", "bikepacking", "gravel"):
        return "cycling_event"
    if has("hiking", "hike", "hikes", "trekking", "trek", "yuruyus\\w*", "doga yuruyus\\w*", "wandern", "wanderung\\w*", "backpacking"):
        return "hiking_event"
    if FAIR.search(full):
        return "outdoor_expo"
    return "outdoor_event"
