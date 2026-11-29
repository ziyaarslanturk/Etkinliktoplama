import unittest
from datetime import date

from collector.main import extract_event_dates, extract_post_links, parse_event_page


class UkkfScraperTest(unittest.TestCase):
    def test_tarih_araligi_ve_yil(self):
        start, end = extract_event_dates("MELEN MACERASI BAŞLIYOR! (18-19 NİSAN 2026)", 2026)
        self.assertEqual(start, date(2026, 4, 18))
        self.assertEqual(end, date(2026, 4, 19))

    def test_yilsiz_tarih_varsayilan_yili_alir(self):
        start, end = extract_event_dates("SAMSUN KAPIKAYA FEST (22-26 TEMMUZ)", 2026)
        self.assertEqual(start, date(2026, 7, 22))
        self.assertEqual(end, date(2026, 7, 26))

    def test_link_ayiklama(self):
        html = """
        <a href="https://www.ukkf.org/2026/09/27/gastroantep-kultur-yolu-festivali/">Etkinlik</a>
        <a href="https://www.ukkf.org/iletisim/">İletişim</a>
        """
        links = extract_post_links(html, "https://www.ukkf.org/etkinlikler/")
        self.assertEqual(links, ["https://www.ukkf.org/2026/09/27/gastroantep-kultur-yolu-festivali/"])

    def test_sayfa_ayristirma(self):
        html = """
        <html>
          <head><meta property="og:image" content="https://www.ukkf.org/img.jpg" /></head>
          <body>
            <article>
              <h1>GASTROANTEP KÜLTÜR YOLU FESTİVALİ</h1>
              <p>Tarih: 3-11 Ekim 2026. Gaziantep'te buluşuyoruz.</p>
            </article>
          </body>
        </html>
        """
        item = parse_event_page(
            "https://www.ukkf.org/2026/09/27/gastroantep-kultur-yolu-festivali/",
            html,
        )
        self.assertIsNotNone(item)
        self.assertEqual(item["start_date"], "2026-10-03")
        self.assertEqual(item["end_date"], "2026-10-11")
        self.assertEqual(item["image"], "https://www.ukkf.org/img.jpg")


if __name__ == "__main__":
    unittest.main()
