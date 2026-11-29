import unittest
from datetime import date

from collector.model import Event
from collector.sources import wplist
from collector.trdates import find_spans, find_time, pick_span, strip_date_only_lines

SRC = {"name": "ukkf", "country": "TR", "default_interest": "camping", "organizer": "UKKF", "timezone": "Europe/Istanbul",
       "country_hints": {"almanya": "DE"}}
TODAY = date(2026, 9, 28)

FOOT = """<h4>Adres</h4><p>Ömerli Mahallesi Kadirova Caddesi No:47/3<br>Çekmeköy / İstanbul</p>
<h4>İletişim Bilgileri</h4><p><b>Murat Arıkan Tel :</b> 0507 221 8637</p>"""
MENU = "<ul><li>UKKF NEDİR ?</li><li>HABERLER</li><li>ETKİNLİKLER</li></ul>"


def post(title, body, pub="27 Eylül 2026", img=""):
    return (f"<html><head><title>{title} – UKKF | Ulusal Kamp ve Karavan Federasyonu</title></head><body>{MENU}"
            f"<h1>{title}</h1><span>0</span><span>{pub}</span><img src=\"https://www.ukkf.org/wp-content/uploads/2024/08/ukkf-logo-yeni-02.png\">"
            f"{img}{body}{FOOT}</body></html>")


GASTRO = post("GASTROANTEP KÜLTÜR YOLU FESTİVALİ",
              "<p><b>GastroAntep Kültür Yolu Festivali</b></p><p><b>ADANA KAMP KARAVAN DERNEĞİ GASTROANTEP’TE!</b></p>"
              "<p>Gaziantep’in eşsiz lezzetleri, kültürü ve festivaliyle buluşuyoruz.</p>"
              "<p><b>Tarih:</b> 3-11 Ekim 2026</p><p><b>Konaklama:</b> Gaziantep Karavan Parkı</p><p><b>Katılım Ücreti:</b></p>"
              "<ul><li>UKKF bünyesindeki dernek üyeleri: 1.000 TL</li><li>Diğer katılımcılar: 2.000 TL</li></ul>",
              img='<img src="https://www.ukkf.org/wp-content/uploads/2026/09/1790506513787.jpg">')

MENEMEN = post("MENEMEN ÇÖMLEK FESTİVALİ BAŞLIYOR!",
               "<h3>İzmir Kamp ve Karavan Derneği’nin düzenlediği Menemen Çömlek Festivali Gölpark Etkinliği başlıyor!</h3>"
               "<ul><li><b>Tarih:</b> 18 – 19 – 20 Eylül (Cuma, Cumartesi, Pazar)</li><li><b>Konum:</b> Menemen Gölpark</li>"
               "<li><b>Kayıt:</b> WhatsApp (0532 396 27 26)</li></ul><p><b>Etkinlik Programı</b></p>"
               "<ul><li><b>18 Eylül Cuma</b><ul><li><b>17.00 – 21.00:</b> Çömlek Festivali gezisi</li></ul></li></ul>",
               pub="11 Eylül 2026")

LISTING = ('<html><body>' +
           ''.join(f'<a href="{u}">x</a><a href="{u}">devami</a>' for u in (
               "https://www.ukkf.org/2026/09/27/gastroantep-kultur-yolu-festivali/",
               "https://www.ukkf.org/2026/09/11/menemen-comlek-festivali-basliyor/",
               "https://www.ukkf.org/2019/10/22/orion-avm-karavan-gunleri/")) +
           '<a href="/etkinlikler/page/2/">2</a><a href="https://www.facebook.com/ukkforg">fb</a>'
           '<a href="/2025/03/27/baska-yazi/">relative</a></body></html>')


class DatesTest(unittest.TestCase):
    R = date(2026, 9, 11)

    def span(self, t, ref=None):
        s = find_spans(t, ref or self.R)
        return (s[0].start.isoformat(), s[0].end.isoformat() if s[0].end else None)

    def test_bicimler(self):
        self.assertEqual(self.span("3-11 Ekim 2026"), ("2026-10-03", "2026-10-11"))
        self.assertEqual(self.span("18 – 19 – 20 Eylül (Cuma, Cumartesi, Pazar)"), ("2026-09-18", "2026-09-20"))
        self.assertEqual(self.span("25 HAZİRAN-5 TEMMUZ 2026"), ("2026-06-25", "2026-07-05"))
        self.assertEqual(self.span("31 Ekim – 3 Kasım", date(2025, 10, 16)), ("2025-10-31", "2025-11-03"))
        self.assertEqual(self.span("10 Mayıs 2026 Pazar günü saat 11:00"), ("2026-05-10", None))

    def test_yil_cikarimi(self):
        self.assertEqual(self.span("10 – 18 Ocak", date(2026, 12, 20)), ("2027-01-10", "2027-01-18"))     # aralikta yayin, ocak etkinligi
        self.assertEqual(self.span("25 Aralık - 3 Ocak 2027"), ("2026-12-25", "2027-01-03"))

    def test_saat_ve_gurultu(self):
        self.assertEqual(find_spans("1.000 TL, 17.00 – 21.00, 0532 396 27 26", self.R), [])
        self.assertEqual(find_time(["Tarih: 10 Mayıs", "saat 11:00'de başlar"]), "11:00")
        self.assertIsNone(find_time(["17.00 – 21.00: gezi"]))
        self.assertEqual(find_spans("32 Ocak 2026", self.R), [])

    def test_yayin_tarihi_satiri_atilir(self):
        lines = strip_date_only_lines(["27 Eylül 2026", "Tarih: 3-11 Ekim 2026"])
        self.assertEqual(lines, ["Tarih: 3-11 Ekim 2026"])
        s = pick_span("Festival", lines, date(2026, 9, 27))
        self.assertEqual(s.start, date(2026, 10, 3))

    def test_baslik_oncelikli(self):
        s = pick_span("SAMSUN KAPIKAYA FEST (22-26 TEMMUZ)", ["Tarih: 1 Ağustos"], date(2026, 6, 23))
        self.assertEqual((s.start, s.end), (date(2026, 7, 22), date(2026, 7, 26)))


class TitleTest(unittest.TestCase):
    def test_tr_title(self):
        self.assertEqual(wplist.tr_title("GASTROANTEP KÜLTÜR YOLU FESTİVALİ"), "Gastroantep Kültür Yolu Festivali")
        self.assertEqual(wplist.tr_title("ISPARTA İNCİ’NİN FESTİVALİ"), "Isparta İnci’nin Festivali")
        self.assertEqual(wplist.tr_title("96. F.I.C.C. RALLİSİ"), "96. F.I.C.C. Rallisi")
        self.assertEqual(wplist.tr_title("3. ADANA KAMP VE KARAVAN FUARI"), "3. Adana Kamp ve Karavan Fuarı")
        self.assertEqual(wplist.tr_title("Karavanist Fuarı 14-22 Aralık"), "Karavanist Fuarı 14-22 Aralık")   # karisik harf: dokunulmaz


class PostTest(unittest.TestCase):
    def test_gastroantep(self):
        e = wplist.parse_post(GASTRO, "https://www.ukkf.org/2026/09/27/g/", date(2026, 9, 27), SRC, TODAY)
        self.assertIsNotNone(e)
        e.normalize()
        self.assertTrue(e.valid())
        self.assertEqual((e.start_date, e.end_date), ("2026-10-03", "2026-10-11"))     # yayin tarihi (27 Eylul) degil
        self.assertEqual(e.title, "Gastroantep Kültür Yolu Festivali")
        self.assertEqual(e.venue, "Gaziantep Karavan Parkı")
        self.assertEqual(e.poster, "https://www.ukkf.org/wp-content/uploads/2026/09/1790506513787.jpg")   # logo degil
        self.assertIn("1.000 TL", e.fee)
        # Baslikta ipucu yok; metinde "Karavan Dernegi / Karavan Parki" gectigi icin karavan kategorisi verilir
        self.assertEqual((e.country, e.organizer, e.interest, e.sub_type), ("TR", "UKKF", "caravan", "caravan_event"))
        self.assertNotIn("Çekmeköy", e.summary)                                                # alt bilgi (adres) govdeye karismaz

    def test_menemen_yilsiz_tarih(self):
        e = wplist.parse_post(MENEMEN, "https://www.ukkf.org/2026/09/11/m/", date(2026, 9, 11), SRC, date(2026, 9, 12))
        self.assertEqual((e.start_date, e.end_date, e.venue), ("2026-09-18", "2026-09-20", "Menemen Gölpark"))
        self.assertIsNone(e.start_time)            # programdaki 17.00 saati etkinlik baslangici sayilmaz

    def test_gecmis_atilir(self):
        self.assertIsNone(wplist.parse_post(MENEMEN, "u", date(2026, 9, 11), SRC, date(2026, 9, 21)))     # 20 Eylul'de bitti
        self.assertIsNotNone(wplist.parse_post(MENEMEN, "u", date(2026, 9, 11), SRC, date(2026, 9, 20)))  # bitis gunu hala gecerli

    def test_haber_ve_tarihsiz_atilir(self):
        kurul = post("OLAĞAN GENEL KURULU TOPLANTI İLANI", "<p>Toplantı 11 Nisan 2026 saat 10.00’da yapılacaktır.</p>")
        self.assertIsNone(wplist.parse_post(kurul, "u", date(2026, 10, 1), SRC, date(2026, 10, 1)))
        tarihsiz = post("Yeni karavan parkı hakkında", "<p>Çok güzel bir park açıldı, hepinizi bekleriz.</p>")
        self.assertIsNone(wplist.parse_post(tarihsiz, "u", date(2026, 9, 27), SRC, TODAY))

    def test_ulke_ipucu(self):
        rally = post("96. F.I.C.C. RALLYE KAYIT SÜRESİ UZATILDI",
                     "<p>Almanya’nın Karpfham kentinde düzenlenecek rallinin tarihi 25 HAZİRAN-5 TEMMUZ 2026.</p>", pub="4 Mayıs 2026")
        e = wplist.parse_post(rally, "u", date(2026, 5, 4), SRC, date(2026, 5, 5))
        self.assertEqual((e.country, e.start_date, e.end_date), ("DE", "2026-06-25", "2026-07-05"))


class ListingTest(unittest.TestCase):
    def test_baglantilar(self):
        links = wplist.post_links(LISTING, "https://www.ukkf.org/etkinlikler/")
        urls = [u for u, _ in links]
        self.assertEqual(len(urls), 4)                                   # tekil; sayfalama ve facebook baglantisi yok
        self.assertEqual(urls[0], "https://www.ukkf.org/2026/09/27/gastroantep-kultur-yolu-festivali/")   # en yeni once
        self.assertIn("https://www.ukkf.org/2025/03/27/baska-yazi/", urls)  # goreli baglanti mutlaklasti


if __name__ == "__main__":
    unittest.main()
