"""Etkinliği uygulamanın 4 Rind kategorisinden birine ayırır: camping, caravan, outdoor_sports, music_nature.
Çok dilli (tr, en, de, ru, ar + fr/es/it/nl/sv) anahtar kelimeler. Uygunsuzsa None döner."""
import re
import unicodedata


def fold(s):
    s = (s or "").replace("İ", "i").replace("ı", "i").casefold()
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _rx(words):
    out = []
    for w in words:
        w = fold(w)
        if w.endswith("|"):
            out.append(re.compile(r"(?<!\w)" + re.escape(w[:-1]) + r"(?!\w)"))
        else:
            out.append(re.compile(r"(?<!\w)" + re.escape(w)))
    return out


CARAVAN = _rx(["karavan", "caravan", "wohnmobil", "wohnwagen", "campervan", "motorhome", "autocaravana", "camping-car",
               "camping car", "camper|", "rv show", "rv rally", "rv expo", "husbil", "husvagn", "kampeerauto", "camperfestival",
               "караван", "автодом", "كرفان", "كارافان"])
CAMPING = _rx(["kamp|", "kampi|", "kampa|", "kamplar|", "kamplari|", "kampcilik", "kampci", "kamp alani", "kamp atesi",
               "kamp festival", "camp|", "camps|", "camping", "campsite", "campground", "glamping", "tent|", "tents|", "bivouac",
               "bivak", "campfire", "campingplatz", "f.i.c.c", "ficc|", "kamp rallisi", "kamp ve karavan", "hamak|", "hammock", "wild camping", "vahsi kamp", "zelten", "zeltplatz", "cadir", "кемпинг", "палаточ", "палатк", "туристический лагер",
               "تخييم", "مخيم", "acampada", "acampamento", "campeggio", "accampamento", "kampeer", "kamperen", "tältning"])
NEG_CAMP = _rx(["boot camp", "bootcamp", "summer camp", "yaz kampi", "yaz okulu", "kids camp", "training camp", "football camp",
                "camp nou", "kamp nou", "camp david", "basketball camp", "day camp", "concentration camp", "konsantrasyon kamp",
                "fitness camp", "coding camp", "tennis camp", "futbol kamp", "spor kampi", "cocuk kampi", "ingilizce kamp",
                "dil kampi", "language camp", "trainingslager", "ferienlager", "sommerlager", "kids|camp"])
OUTDOOR = {
    "trekking": _rx(["trekking", "trek|", "hiking", "hike|", "hikes|", "yuruyus", "doga yuruyusu", "patika", "nature walk", "wandern",
                     "wanderung", "wandertag", "randonnee", "senderismo", "escursion", "походы", "поход|", "треккинг", "пеший",
                     "رحلات", "رحلة جبلية", "yurume", "dag yuruyus", "yuruyus grubu", "yuruyus etkinlik", "sky running", "skyrunning", "wanderung", "randonnee", "escursion", "hikers|", "ramblers", "walking festival"]),
    "climbing": _rx(["climbing", "tirmanis", "dagcilik", "alpinizm", "alpinism", "mountaineering", "bouldering", "via ferrata", "zirve tirmanis", "dag tirmanis", "kaya tirmanis", "ekspedisyon", "expedition", "buz tirmanis", "ice climbing", "alpine club", "alpenverein", "club alpino",
                     "bergsteigen", "klettern", "alpinisme", "escalada", "arrampicata", "скалолаз", "альпинизм", "تسلق"]),
    "water_sports": _rx(["rafting", "kano|", "canoe", "kayak|", "kayaking", "dalis", "diving", "scuba", "surf|", "surfing", "kitesurf",
                         "windsurf", "sup|", "stand up paddle", "paddleboard", "wakeboard", "su sporlari", "рафтинг", "каяк", "серфинг",
                         "تجديف", "غوص"]),
    "cycling": _rx(["cycling tour", "bisiklet turu", "bikepacking", "mtb|", "gravel", "mountain bike", "dag bisikleti", "radtour",
                    "mountainbike", "велотур", "велопоход", "gran fondo"]),
    "winter_sports": _rx(["ski|", "skiing", "snowboard", "snowshoe", "kayak merkezi", "kayakla", "ski touring", "skitour", "лыж",
                          "сноуборд", "تزلج"]),
    "running": _rx(["trail run", "trail running", "ultra trail", "ultra-trail", "ultratrail", "ultramarathon", "ultra marathon", "dag kosusu",
                    "patika kosu", "trailrun", "berglauf", "traillauf", "трейл", "скайраннинг", "orienteering", "oryantiring"]),
    "fishing": _rx(["fishing", "balik tutma", "balik avi", "olta", "angeln", "pesca", "рыбалк", "صيد السمك"]),
    "air_sports": _rx(["paragliding", "yamac parasutu", "paraglider", "skydiving", "paramotor", "gleitschirm", "параплан", "ركوب المظلات"]),
    "offroad": _rx(["offroad", "off-road", "off road", "4x4", "jeep safari", "arazi arac", "arazi turu", "geländewagen", "abenteuer & allrad", "abenteuer und allrad"]),
    "outdoor": _rx(["outdoor|", "outdoors|", "doga sporlari", "doga etkinlik", "adventure race", "macera yarisi", "survival", "bushcraft",
                    "safari|", "atli tur", "horse trek", "wildlife", "turizm festival", "doga festival", "nature festival", "naturfest",
                    "dag festival", "mountain festival", "mountain film", "outdoor festival"]),
}
MUSIC = _rx(["concert", "konser", "festival", "live music", "canli muzik", "open air", "open-air", "acik hava", "music festival",
             "muzik festival", "konzert", "festivalen", "концерт", "фестивал", "حفل", "مهرجان", "gig|", "jazz|", "dj set", "recital",
             "senfoni", "symphony", "orchestra", "orkestra", "rock|", "unplugged", "acoustic", "akustik", "turne|", "tour dates"])
FESTIVAL = _rx(["festival", "fest|", "фестивал", "مهرجان"])
MUSIC_TYPES = {"musicevent", "festival"}


def _hit(rxs, text):
    return any(r.search(text) for r in rxs)


def _count(rxs, text):
    return sum(1 for r in rxs if r.search(text))


def classify(title, description="", keywords=(), types=(), genre=""):
    t = fold(title)
    k = fold(" ".join([*keywords, genre] if isinstance(keywords, (list, tuple)) else [str(keywords), genre]))
    d = fold(description)[:1500]
    strong = t + " " + k
    types = set(types or ())
    music_type = bool(types & MUSIC_TYPES)
    neg = _hit(NEG_CAMP, strong) or _hit(NEG_CAMP, d[:300])

    if music_type:
        if _hit(FESTIVAL, t) and not neg:
            if _hit(CARAVAN, t):
                return "caravan", "festival"
            if _hit(CAMPING, t):
                return "camping", "festival"
        return "music_nature", "festival" if (_hit(FESTIVAL, t) or "festival" in types) else "concert"

    if _hit(CARAVAN, strong) or _count(CARAVAN, d) >= 2:
        return "caravan", "caravan_event"
    if not neg and (_hit(CAMPING, strong) or _count(CAMPING, d) >= 2):
        return "camping", "festival" if _hit(FESTIVAL, strong) else "camp_event"
    for grp, rxs in OUTDOOR.items():
        if _hit(rxs, strong) or _count(rxs, d) >= 2:
            return "outdoor_sports", grp
    if "sportsevent" in types:
        return None                       # stadyum/salon maçları: doğa etkinliği değil
    if _hit(MUSIC, strong):
        return "music_nature", "festival" if _hit(FESTIVAL, strong) else "concert"
    return None
