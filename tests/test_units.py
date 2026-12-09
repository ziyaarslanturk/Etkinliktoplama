"""Birim testleri: çıkarma, tarih, fiyat, afiş, sınıflandırma, tekilleştirme, üst sınırlar."""
import json, os, sys
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rindbot import config
from rindbot.dates import extract_dates
from rindbot.classify import classify
from rindbot.extract import events_from_html, ics_events, rss_links, sitemap_entries
from rindbot.normalize import parse_dt, poster_url, price_text, to_cc, to_event
from rindbot.store import build_feeds, dedupe, prune_db, standardize, update_db

ok = 0
def check(c, m):
    global ok
    assert c, "BAŞARISIZ: " + m; ok += 1; print("  ✓", m)
T = date.today(); d = lambda n: (T + timedelta(days=n)).isoformat()

# --- çıkarma
h = '<script type="application/ld+json">[{"@type":"Organization","name":"x"},{"@type":"Event","name":"A &amp; B Fest","startDate":"%s","subEvent":[{"@type":"MusicEvent","name":"Alt Konser","startDate":"%s"}]}]</script><script type="application/ld+json">{"@graph":[{"@type":"SportsEvent","name":"Koşu","startDate":"%s"}]}</script>' % (d(5), d(6), d(7))
ev, _ = events_from_html(h, "https://x.test/p")
check(len(ev) == 3 and {e["name"] for e in ev} == {"A &amp; B Fest", "Alt Konser", "Koşu"}, "iç içe: dizi, subEvent, @graph, birden çok script")
check(events_from_html("<html><body>yok</body></html>", "https://x.test")[0] == [], "etkinliksiz sayfa boş döner")
check(events_from_html('<script type="application/ld+json">{bozuk</script>', "https://x.test")[0] == [], "tamamen bozuk JSON-LD çökertmez")
kind, ents = sitemap_entries('<urlset><url><loc>https://a/x?a=1&amp;b=2</loc><lastmod>2026-01-02T10:00:00Z</lastmod></url><url><loc><![CDATA[https://a/y]]></loc></url></urlset>')
check(kind == "urlset" and ents == [("https://a/x?a=1&b=2", "2026-01-02"), ("https://a/y", None)], "sitemap: &amp;, CDATA, lastmod")
check(rss_links('<feed><entry><link href="https://a/e1"/></entry><entry><link>https://a/e2</link></entry></feed>') == ["https://a/e1", "https://a/e2"], "Atom ve RSS bağlantıları")
ics = "BEGIN:VEVENT\nSUMMARY:Uzun\\, satır\nDTSTART:20261205T170000Z\nEND:VEVENT\nBEGIN:VEVENT\nSUMMARY:Tarihsiz\nEND:VEVENT"
check(len(ics_events(ics)) == 1 and ics_events(ics)[0]["name"] == "Uzun, satır", "ICS: tarihsiz kayıt atlanır, kaçışlı virgül")

# --- tarih
for v, exp in [("2026-12-05T20:00:00+03:00", ("2026-12-05", "20:00")), ("2026-12-05", ("2026-12-05", "")), ("05.12.2026 21:30", ("2026-12-05", "21:30")),
               ("2026-12-05T00:00:00", ("2026-12-05", "")), ("20261205", ("2026-12-05", "")), ("2026-02-31", (None, "")), ("saçma", (None, "")), (None, (None, "")),
               ("1999-01-01", (None, ""))]:
    check(parse_dt(v) == exp, f"parse_dt({v!r}) = {exp}")
check(parse_dt("2026-12-05T17:00:00Z", tz="Europe/Istanbul") == ("2026-12-05", "20:00"), "UTC -> kaynağın yerel saati")
check(parse_dt("12/05/2026", dayfirst=False) == ("2026-12-05", ""), "ay-gün-yıl (ABD) kaynaklar")

# --- fiyat / afiş / ülke
check(price_text({"price": "0"})[0] == "Free" and price_text([{"price": "1.250,5"}])[0] == "", "ücretsiz; çözülemeyen fiyat boş")
check(price_text({"lowPrice": 99.5, "priceCurrency": "EUR"})[0] == "99.50 EUR", "lowPrice + para birimi")
b = "https://x.test/e/1"
check(poster_url({"image": "/a/p.jpg"}, b) == "https://x.test/a/p.jpg" and poster_url({"image": "//cdn.x/p.png"}, b) == "https://cdn.x/p.png", "göreli ve //'li afiş adresi")
check(poster_url({"image": ["data:image/png;base64,xx", "/img/logo.png", "/x.svg", "/ok.jpg"]}, b) == "https://x.test/ok.jpg", "data:, logo ve svg afişler elenir")
check(poster_url({"image": [{"@type": "ImageObject", "contentUrl": "http://c.x/p.jpg"}]}, b) == "https://c.x/p.jpg", "ImageObject + http->https")
check([to_cc(x) for x in ("TR", "tr", "Turkey", "Türkiye", "TUR", "uk", "Deutschland", "", None, "Atlantis")] == ["TR", "TR", "TR", "TR", "TR", "GB", "DE", "", "", ""], "ülke adı/kodu çözümleme")

# --- sınıflandırma
for t, ty, exp in [("Kampüs Günleri", {"event"}, None), ("Boot Camp", {"event"}, None), ("Yaz Kampı Çocuk", {"event"}, None), ("Rock'n Coke Festival", {"musicevent"}, "music_nature"),
                   ("Karavan Fuarı", {"event"}, "caravan"), ("Gece Kamp Ateşi Buluşması", {"event"}, "camping"), ("Ekstrem Rafting Yarışı", {"sportsevent"}, "outdoor_sports"),
                   ("Fenerbahçe - Beşiktaş", {"sportsevent"}, None), ("Kitap Fuarı", {"event"}, None), ("Wandern im Allgäu", {"event"}, "outdoor_sports"),
                   ("Ночной поход", {"event"}, "outdoor_sports"), ("مهرجان الموسيقى", {"event"}, "music_nature")]:
    r = classify(t, "", [], ty); check((r[0] if r else None) == exp, f"classify({t!r}) -> {exp}")

# --- to_event: ülke olmadan atlanır; kaynak ipucu
src = {"name": "t"}
raw = {"@type": "Event", "name": "Dağ Yürüyüşü Festivali", "startDate": d(10), "location": {"@type": "Place", "name": "Köy", "address": {"addressLocality": "Y"}}}
check(to_event(raw, src, "https://site.example/x")[1] == "no_country", "ülke bulunamazsa 'no_country' (yanlış ülkeye yazılmaz)")
check(to_event(raw, {**src, "country": "TR"}, "https://site.example/x")[0]["location"]["country_code"] == "TR", "kaynağın ülkesi kullanılır")
check(to_event(raw, src, "https://site.com.tr/x")[0]["location"]["country_code"] == "TR", "alan adı uzantısından (.tr) ülke")
check(to_event({**raw, "startDate": d(900)}, {"country": "TR"}, "https://s.tr/x")[1] == "far" and to_event({**raw, "endDate": d(200)}, {"country": "TR"}, "https://s.tr/x")[1] == "long", "çok uzak / çok uzun süren ilan elenir")
check(to_event({**raw, "name": "Genel Toplantı", "startDate": d(3)}, {"country": "TR", "interest": "camping"}, "https://s.tr/x")[0]["classification"]["interest"] == "camping", "kaynak 'interest' ipucu uygulanır")

# --- tekilleştirme + üst sınırlar
def mk(title, sd, cc="TR", city="", poster=None, summary=""):
    return {"id": title + sd, "title": title, "poster_url": poster, "classification": {"interest": "camping", "sub_type": "x"},
            "schedule": {"start_date": sd, "start_time": "", "end_date": sd}, "location": {"country_code": cc, "city": city, "venue_name": ""},
            "details": {"summary": summary, "organizer": "", "entry_fee": ""}, "links": {}, "source": {"name": title}}
out = dedupe([mk("Kaz Dağları Kamp Festivali", d(5), poster="https://p/1.jpg"), mk("Kazdağları Kamp Festivali", d(5), summary="uzun açıklama"), mk("Başka Etkinlik", d(5)), mk("Kaz Dağları Kamp Festivali", d(6))])
check(len(out) == 3, "benzer başlık + aynı gün + aynı ülke birleşir; farklı gün birleşmez")
m = [e for e in out if e["schedule"]["start_date"] == d(5) and "Kaz" in e["title"]][0]
check(m["poster_url"] and m["details"]["summary"] == "uzun açıklama", "birleşirken afiş ve en uzun açıklama korunur")
check(len(dedupe([mk("Konser", d(5), city="İstanbul"), mk("Konser", d(5), city="Ankara")])) == 2, "aynı ad farklı şehir = farklı etkinlik")
big = {f"i{n}": mk(f"Etkinlik numara {n} {'abcdefghij'[n % 10]}x{n*7919 % 1000}", d(1 + n % 300), cc="TR" if n % 2 else "DE") for n in range(6000)}
per, allv = build_feeds(big, T)
check(all(len(v) <= config.MAX_PER_COUNTRY for v in per.values()) and len(allv) <= config.MAX_ALL, f"üst sınırlar: ülke ≤{config.MAX_PER_COUNTRY}, events.json ≤{config.MAX_ALL}")
check(all(a["schedule"]["start_date"] <= b["schedule"]["start_date"] for a, b in zip(allv, allv[1:])), "events.json tarihe göre sıralı")
db = {"a": {**mk("Eski", d(-3)), "_seen": d(0)}, "b": {**mk("Kayıp", d(5)), "_seen": d(-10)}, "c": {**mk("Taze", d(5)), "_seen": d(0)}}
prune_db(db, T); check(set(db) == {"c"}, "süresi dolan ve 7 gündür görünmeyen kayıt silinir")

# --- yazım standardı, iptal, updated kararlılığı
a = mk("A etkinliği", d(5), city="Istanbul"); b = mk("B etkinliği", d(6), city="İstanbul"); c2 = mk("C etkinliği", d(7), city="İstanbul"); e2 = mk("D etkinliği", d(8), city="ISTANBUL")
a["details"]["organizer"] = "doğa derneği"; b["details"]["organizer"] = "Doğa Derneği"; c2["details"]["organizer"] = "Doğa Derneği"
st = standardize([a, b, c2, e2])
check({x["location"]["city"] for x in st} == {"İstanbul"} and {x["details"]["organizer"] for x in st if x["details"]["organizer"]} == {"Doğa Derneği"}, "şehir/organizatör yazımı en yaygın biçime standartlaşır")
check(a["location"]["city"] == "Istanbul", "standartlaştırma kaynak kaydı bozmaz (kopya üzerinde)")
same = standardize([mk("X", d(5), cc="TR", city="Izmir"), mk("Y", d(5), cc="DE", city="Izmir")])
check(len({x["location"]["city"] for x in same}) == 1, "aynı yazım ülkeler arası karışmaz")
cx = {"@type": "Event", "name": "İptal Kamp Şenliği", "startDate": d(10), "eventStatus": "https://schema.org/EventCancelled", "location": {"name": "X", "address": {"addressLocality": "Y"}}}
check(to_event(cx, {"country": "TR"}, "https://s.tr/x")[1] == "cancelled" and to_event({**cx, "eventStatus": "https://schema.org/EventPostponed"}, {"country": "TR"}, "https://s.tr/x")[1] == "cancelled", "iptal/ertelenen etkinlik alınmaz")
ev0, _w = to_event({**cx, "eventStatus": "https://schema.org/EventScheduled"}, {"country": "TR"}, "https://s.tr/x")
db2 = {}; update_db(db2, [ev0], T); first = db2[ev0["id"]]["updated"]
ev1 = dict(ev0, updated=(T + timedelta(days=3)).isoformat()); update_db(db2, [ev1], T + timedelta(days=3))
check(db2[ev0["id"]]["updated"] == first, "içerik değişmediyse 'updated' değişmez (dosya yeniden yazılmaz)")
ev2 = json.loads(json.dumps(ev0)); ev2["details"]["summary"] = "yeni açıklama"; ev2["updated"] = (T + timedelta(days=4)).isoformat(); update_db(db2, [ev2], T + timedelta(days=4))
check(db2[ev0["id"]]["updated"] == ev2["updated"], "içerik değişince 'updated' güncellenir")

# --- dil kopyaları
def tr(title, url, poster="https://p/x.jpg", cc="EE", st="", venue="Tallinn", d1=5):
    e = mk(title, d(d1), cc=cc, poster=poster); e["links"] = {"official_url": url}; e["schedule"]["start_time"] = st; e["location"]["venue_name"] = venue; return e
three = dedupe([tr("Jõulujazz – ein Musikfestival", "https://v.ee/de/festival-x"), tr("Jõulujazz music festival", "https://v.ee/en/festival-x"), tr("Perinteinen Joulujazz", "https://v.ee/fi/festival-x")])
check(len(three) == 1 and three[0]["title"] == "Jõulujazz music festival", "aynı afiş+tarih: 3 dildeki kayıt tek kayıt, İngilizce başlık seçilir")
tk = dedupe([tr("Piano Recital Featuring Dance", "https://b.com/etkinlik/1/TURKIYE/en/x", poster=None, cc="TR", st="20:00", venue="CRR", d1=7), tr("Dans Kültürüyle Piyano Resitali", "https://b.com/etkinlik/1/TURKIYE/tr/x", poster=None, cc="TR", st="20:00", venue="CRR", d1=7)])
check(len(tk) == 1 and tk[0]["title"].startswith("Dans"), "aynı gün/saat/mekân: iki dil tek kayıt, TR için Türkçe başlık seçilir")
two = dedupe([tr("Konser A", "https://b.com/a", poster=None, cc="TR", st="20:00", venue="CRR", d1=7), tr("Konser B", "https://b.com/b", poster=None, cc="TR", st="20:00", venue="Başka Salon", d1=7), tr("Konser C", "https://b.com/c", poster=None, cc="TR", st="22:00", venue="CRR", d1=7)])
check(len(two) == 3, "farklı mekân ya da farklı saat = farklı etkinlik (yanlış birleştirme yok)")
check(len(dedupe([tr("A", "https://s/x", poster="https://p/1.jpg", d1=5), tr("B", "https://s/y", poster="https://p/1.jpg", d1=9)])) == 2, "aynı afiş ama farklı tarih = farklı etkinlik")

# --- düz yazıdan tarih
T0 = date(2026, 12, 7)
for t, exp in [("Tarih: 3-11 Ekim 2027", ("2027-10-03", "2027-10-11")), ("18 - 19 - 20 Eylül 2027", ("2027-09-18", "2027-09-20")), ("3 Şubat - 7 Şubat 2027", ("2027-02-03", "2027-02-07")),
               ("October 3-5, 2027", ("2027-10-03", "2027-10-05")), ("vom 3.-5. Oktober 2027", ("2027-10-03", "2027-10-05")), ("03.02.2027 - 07.02.2027", ("2027-02-03", "2027-02-07")),
               ("5 mayıs", ("2027-05-05", "2027-05-05")), ("29 Aralık - 2 Ocak", ("2026-12-29", "2027-01-02")), ("del 3 al 5 de septiembre de 2027", ("2027-09-03", "2027-09-05")), ("3 Ekim 2025", None), ("Ekim 2027 sayısı", None), ("12 Mart 2027, 2025 yılı", ("2027-03-12", "2027-03-12"))]:
    check(extract_dates(t, T0) == exp, f"extract_dates({t!r}) = {exp}")
print(f"\nTÜM KONTROLLER GEÇTİ ({ok})")
