import json
import os
import tempfile
import unittest
from datetime import date

from collector import main as botmain
from collector import store
from collector.classify import classify
from collector.model import Event
from collector.sources import ics as ics_src
from collector.sources import jsonld as jsonld_src
from collector.sources import ticketmaster as tm
from collector.util import fold, parse_wall

TODAY = date(2026, 11, 29)


class ClassifyTest(unittest.TestCase):
    def test_kategoriler(self):
        self.assertEqual(classify("Karavan Fuarı 2027"), ("caravan", "caravan_expo"))
        self.assertEqual(classify("Wohnmobil Messe Düsseldorf"), ("caravan", "caravan_expo"))
        self.assertEqual(classify("Kamp Festivali Kaş"), ("camping", "camping_festival"))
        self.assertEqual(classify("Trekking: Kaçkar Zirve"), ("outdoor_sports", "hiking_event"))
        self.assertEqual(classify("Balık Av Fuarı"), ("outdoor_sports", "fishing_expo"))
        self.assertEqual(classify("Ultra Trail Cappadocia"), ("outdoor_sports", "trail_run"))
        self.assertEqual(classify("Rock Open Air"), ("music_nature", "open_air_concert"))
        self.assertEqual(classify("Ankara Konseri"), ("music_nature", "concert"))

    def test_alakasiz_alinmaz(self):
        self.assertIsNone(classify("Tarım Fuarı"))
        self.assertIsNone(classify("Kampanya Günleri"))      # 'kamp' kelimesi degil
        self.assertIsNone(classify("Bilgisayar Fuarı"))

    def test_aciklama_varsayilan_taranmaz(self):
        self.assertIsNone(classify("Genç Girişimciler Zirvesi", "kamp alanında yapılır"))
        self.assertEqual(classify("Genç Zirvesi", "kamp alanında yapılır", use_text=True)[0], "camping")

    def test_fold_turkce(self):
        self.assertEqual(fold("IŞIK Dağcılık"), "isik dagcilik")


class DateTest(unittest.TestCase):
    def test_duvar_saati(self):
        self.assertEqual(parse_wall("2027-05-14T18:30:00+03:00"), ("2027-05-14", "18:30"))
        self.assertEqual(parse_wall("2027-05-14"), ("2027-05-14", None))
        self.assertEqual(parse_wall("2027-05-14T18:30:00Z"), ("2027-05-14", None))   # UTC: yerel saat bilinmez
        self.assertEqual(parse_wall("2027-02-30"), (None, None))
        self.assertEqual(parse_wall("yarin"), (None, None))


TM_SAMPLE = {
    "id": "Z1", "name": "Kaş Kamp Festivali", "url": "https://tm.example/e/1",
    "images": [{"url": "https://img/a.jpg", "width": 300, "ratio": "4_3"}, {"url": "https://img/b.jpg", "width": 1024, "ratio": "16_9"}],
    "dates": {"start": {"localDate": "2027-07-10", "localTime": "18:00:00"}, "timezone": "Europe/Istanbul", "status": {"code": "onsale"}},
    "classifications": [{"segment": {"name": "Music"}, "genre": {"name": "Rock"}}],
    "priceRanges": [{"min": 500, "max": 900, "currency": "TRY"}],
    "promoter": {"name": "Bilet Org"},
    "_embedded": {"venues": [{"name": "Kaş Plajı", "city": {"name": "Kaş"}, "country": {"countryCode": "TR"}}]},
}


class TicketmasterTest(unittest.TestCase):
    def test_parse(self):
        e = tm.parse_event(TM_SAMPLE).normalize()
        self.assertTrue(e.valid())
        self.assertEqual((e.interest, e.sub_type), ("camping", "camping_festival"))
        self.assertEqual((e.start_date, e.start_time, e.country, e.city), ("2027-07-10", "18:00", "TR", "Kaş"))
        self.assertEqual(e.poster, "https://img/b.jpg")
        self.assertEqual(e.fee, "500\u2013900 TRY")

    def test_iptal_ve_alakasiz(self):
        c = json.loads(json.dumps(TM_SAMPLE)); c["dates"]["status"]["code"] = "cancelled"
        self.assertIsNone(tm.parse_event(c))
        o = json.loads(json.dumps(TM_SAMPLE)); o["name"] = "Basketbol Maçı"; o["classifications"][0]["segment"]["name"] = "Sports"
        self.assertIsNone(tm.parse_event(o))


HTML = """<html><head><script type="application/ld+json">
{"@context":"https://schema.org","@graph":[
 {"@type":"ExhibitionEvent","name":"İstanbul Karavan Fuarı","startDate":"2027-03-05","endDate":"2027-03-08",
  "location":{"@type":"Place","name":"Tüyap","address":{"@type":"PostalAddress","addressLocality":"İstanbul","addressCountry":"TR"}},
  "offers":{"@type":"Offer","price":"0","priceCurrency":"TRY"},"image":"https://x/y.jpg","url":"https://fuar.example/karavan"},
 {"@type":"Organization","name":"Not an event"},
 {"@type":"Event","name":"Muhasebe Semineri","startDate":"2027-03-06"}]}
</script></head></html>"""


class JsonLdTest(unittest.TestCase):
    def test_parse(self):
        evs = jsonld_src.parse_html(HTML, {"name": "t", "country": "TR"}, "https://fuar.example/")
        self.assertEqual(len(evs), 1)                       # semineri alakasiz: alinmaz
        e = evs[0].normalize()
        self.assertEqual((e.interest, e.sub_type, e.city, e.country, e.fee), ("caravan", "caravan_expo", "İstanbul", "TR", "Free"))
        self.assertEqual((e.start_date, e.end_date), ("2027-03-05", "2027-03-08"))

    def test_default_interest(self):
        h = HTML.replace("Muhasebe Semineri", "Genel Toplantı")
        evs = jsonld_src.parse_html(h, {"name": "t", "country": "TR", "default_interest": "outdoor_sports"}, "u")
        self.assertEqual(len(evs), 2)


ICS = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//t//t//EN
BEGIN:VEVENT
UID:1
DTSTAMP:20261101T000000Z
DTSTART;VALUE=DATE:20261205
DTEND;VALUE=DATE:20261207
SUMMARY:Kaçkar Trekking Turu
LOCATION:Ayder Yaylası\\, Rize
END:VEVENT
BEGIN:VEVENT
UID:2
DTSTAMP:20261101T000000Z
DTSTART;TZID=Europe/Istanbul:20261212T100000
SUMMARY:Haftalık Doğa Yürüyüşü
RRULE:FREQ=WEEKLY;COUNT=3
END:VEVENT
BEGIN:VEVENT
UID:3
DTSTAMP:20261101T000000Z
DTSTART:20261210T180000Z
SUMMARY:Karavan Buluşması
END:VEVENT
END:VCALENDAR
""".replace("\n", "\r\n").encode("utf-8")


class IcsTest(unittest.TestCase):
    def test_parse(self):
        evs = ics_src.parse_ics(ICS, {"name": "k", "country": "TR"}, TODAY, 200)
        by = {}
        for e in evs:
            by.setdefault(e.title, []).append(e.normalize())
        trek = by["Kaçkar Trekking Turu"][0]
        self.assertEqual((trek.start_date, trek.end_date, trek.start_time), ("2026-12-05", "2026-12-06", None))   # tum gun: bitis dahil degil
        self.assertEqual((trek.venue, trek.city), ("Ayder Yaylası", "Rize"))
        self.assertEqual(len(by["Haftalık Doğa Yürüyüşü"]), 3)                                             # tekrarlar acildi
        self.assertEqual(by["Haftalık Doğa Yürüyüşü"][0].start_time, "10:00")
        self.assertIsNone(by["Karavan Buluşması"][0].start_time)                                           # UTC damgasi: saat atilir


def ev(title, start, end=None, src="manual", seen="2026-11-01", cc="TR"):
    e = Event(title=title, interest="camping", sub_type="camping_event", start_date=start, end_date=end, source=src, country=cc, seen=seen)
    return e.normalize()


class StoreTest(unittest.TestCase):
    def test_gecmis_silinir_bugun_kalir(self):
        old = {e.id: e.to_json() for e in (ev("Dun bitti", "2026-11-27", "2026-11-28"), ev("Bugun biter", "2026-11-28", "2026-11-29"),
                                           ev("Gelecek", "2026-12-20"))}
        out = store.merge(old, [], set(), TODAY)
        self.assertEqual(sorted(r["title"] for r in out.values()), ["Bugun biter", "Gelecek"])

    def test_kaynak_hata_verirse_eski_korunur_basarili_ise_eskiyen_silinir(self):
        e = ev("Iptal olmus", "2027-01-10", src="ics:a", seen="2026-10-01")   # 59 gundur gorulmedi
        old = {e.id: e.to_json()}
        self.assertEqual(len(store.merge(old, [], set(), TODAY)), 1)           # kaynak hata verdi: korunur
        self.assertEqual(len(store.merge(old, [], {"ics:a"}, TODAY)), 0)       # kaynak basarili ama listede yok: silinir

    def test_taze_kayit_ezer_ve_ufuk(self):
        a = ev("Kamp", "2026-12-20"); a.seen = "2026-11-29"
        far = ev("Cok uzak", "2029-01-01")
        out = store.merge({}, [a, far], {"manual"}, TODAY, horizon_days=540)
        self.assertEqual([r["title"] for r in out.values()], ["Kamp"])

    def test_yazma_ve_ulke_dosyalari(self):
        with tempfile.TemporaryDirectory() as d:
            recs = {e.id: e.to_json() for e in (ev("A", "2026-12-01"), ev("B", "2026-12-02", cc="DE"))}
            os.makedirs(os.path.join(d, "events")); open(os.path.join(d, "events", "FR.json"), "w").write("{}")
            counts = store.write_all(d, recs, 100, 100)
            self.assertEqual(counts, {"TR": 1, "DE": 1})
            self.assertFalse(os.path.exists(os.path.join(d, "events", "FR.json")))   # bosalan ulke dosyasi silindi
            allj = json.load(open(os.path.join(d, "events.json"), encoding="utf-8"))
            self.assertEqual(allj["count"], 2)

    def test_sinir(self):
        recs = [ev(f"E{i}", f"2026-12-{i + 1:02d}").to_json() for i in range(10)]
        self.assertEqual(len(store.cap(recs, 3)), 3)
        self.assertEqual(store.cap(recs, 3)[0]["title"], "E0")


class AppContractTest(unittest.TestCase):
    """Uygulamanin RindRepo.fromPipeline'inin bekledigi alanlar."""
    def test_alanlar(self):
        j = ev("Karavan Fuari", "2027-03-05", "2027-03-08").to_json()
        for k in ("id", "title", "poster_url"):
            self.assertIn(k, j)
        self.assertIn(j["classification"]["interest"], ("camping", "caravan", "outdoor_sports", "music_nature"))
        for k in ("start_date", "end_date", "start_time", "timezone"):
            self.assertIn(k, j["schedule"])
        for k in ("venue_name", "city", "country_code"):
            self.assertIn(k, j["location"])
        for k in ("summary", "organizer", "entry_fee"):
            self.assertIn(k, j["details"])
        for k in ("official_url", "ticket_or_register_url"):
            self.assertIn(k, j["links"])
        self.assertRegex(j["schedule"]["start_date"], r"^\d{4}-\d{2}-\d{2}$")


class TicketmasterCollectTest(unittest.TestCase):
    """Sayfalama, tekrar eden kayit, hata toleransi ve tum istekler basarisizsa hata."""
    def _resp(self, status, body):
        from unittest import mock
        r = mock.Mock(); r.status_code = status; r.json.return_value = body
        r.raise_for_status.side_effect = None if status < 400 else Exception(f"HTTP {status}")
        return r

    def test_collect(self):
        from unittest import mock
        page = {"_embedded": {"events": [TM_SAMPLE, TM_SAMPLE]}, "page": {"totalPages": 1}}
        sess = mock.Mock(); sess.get.return_value = self._resp(200, page)
        with mock.patch.dict(os.environ, {"TICKETMASTER_API_KEY": "k"}), mock.patch.object(tm, "session", return_value=sess), \
             mock.patch.object(tm.time, "sleep"):
            out = tm.collect({"countries": ["TR", "DE"], "keywords": ["festival"], "max_pages": 2}, TODAY, 540)
        self.assertEqual(len(out), 1)                       # ayni TM kimligi bir kez

    def test_hepsi_basarisiz(self):
        from unittest import mock
        sess = mock.Mock(); sess.get.return_value = self._resp(500, {})
        with mock.patch.dict(os.environ, {"TICKETMASTER_API_KEY": "k"}), mock.patch.object(tm, "session", return_value=sess), \
             mock.patch.object(tm.time, "sleep"):
            with self.assertRaises(RuntimeError):
                tm.collect({"countries": ["TR"], "keywords": ["festival"], "max_pages": 1}, TODAY, 540)

    def test_anahtar_yoksa_hata(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"TICKETMASTER_API_KEY": ""}):
            with self.assertRaises(RuntimeError):
                tm.collect({"countries": ["TR"], "keywords": ["x"]}, TODAY, 540)


class EndToEndTest(unittest.TestCase):
    def test_calistir(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "config")); os.makedirs(os.path.join(root, "data")); os.makedirs(os.path.join(root, "docs"))
            open(os.path.join(root, "config", "sources.yml"), "w").write("settings: {docs_dir: docs}\nticketmaster: {enabled: false}\n")
            open(os.path.join(root, "data", "manual_events.yml"), "w", encoding="utf-8").write(
                '- {title: "Karavan Fuarı", start_date: "2026-12-10", end_date: "2026-12-12", city: "İstanbul", country: TR}\n'
                '- {title: "Eski Kamp", start_date: "2026-01-10", country: TR, interest: camping}\n'
                '- {title: "Alakasiz Fuar", start_date: "2026-12-11", country: TR}\n')
            self.assertEqual(botmain.run(root, TODAY), 0)
            j = json.load(open(os.path.join(root, "docs", "events.json"), encoding="utf-8"))
            self.assertEqual([e["title"] for e in j["events"]], ["Karavan Fuarı"])   # gecmis ve alakasiz yok
            # ertesi ay: etkinlik gecti -> silinir
            self.assertEqual(botmain.run(root, date(2026, 12, 13)), 0)
            j = json.load(open(os.path.join(root, "docs", "events.json"), encoding="utf-8"))
            self.assertEqual(j["events"], [])
            self.assertFalse(os.path.exists(os.path.join(root, "docs", "events", "TR.json")))


if __name__ == "__main__":
    unittest.main()
