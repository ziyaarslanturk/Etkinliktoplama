"""sources.yml yazımı ve 'yalnızca ana sayfa adresi' senaryoları."""
import json, os, sys, tempfile, threading, time
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rindbot import config
config.HOST_DELAY_S = 0.02
from rindbot.crawl import Ctx, crawl_source
from rindbot.http import Fetcher
from rindbot.run import load_sources
ok = 0
def check(c, m):
    global ok
    assert c, "BAŞARISIZ: " + m; ok += 1; print("  ✓", m)
d = lambda n: (date.today() + timedelta(days=n)).isoformat()
def page(name, n, cc="TR"): return '<script type="application/ld+json">' + json.dumps({"@type": "Event", "name": name, "startDate": d(n) + "T10:00", "location": {"@type": "Place", "name": "Yer", "address": {"addressLocality": "Bolu", "addressCountry": cc}}}) + "</script>"

LOG = []
SITES = {  # port -> sayfalar
    "nomap": {"/": '<a href="/etkinlikler/doga-yuruyusu">a</a><a href="/hakkimizda">b</a><a href="/etkinlikler/kamp-senligi">c</a>' + page("Anasayfa Trekking Buluşması", 12),
              "/etkinlikler/doga-yuruyusu": page("Abant Doğa Yürüyüşü", 20), "/etkinlikler/kamp-senligi": page("Yedigöller Kamp Şenliği", 25), "/hakkimizda": "x"},
    "withmap": {"/robots.txt": "User-agent: *\nAllow: /\n", "/": "<html>ana</html>",
                "/sitemap.xml": '<urlset><url><loc>%(B)s/events/a</loc></url><url><loc>%(B)s/gizli/x</loc></url></urlset>',
                "/events/a": page("Sitemap Trekking Turu", 15)},
    "empty": {"/": "<html>etkinlik yok</html>"},
    "wp": {"/sitemap.xml": '<urlset><url><loc>%(B)s/esme-kamp</loc></url><url><loc>%(B)s/haber-genel</loc></url><url><loc>%(B)s/agri-tirmanis</loc></url><url><loc>%(B)s/aidat</loc></url><url><loc>%(B)s/kampta</loc></url><url><loc>%(B)s/tag/kamp/</loc></url></urlset>',
           "/esme-kamp": '<html><head><meta property="og:image" content="/img/esme.jpg"></head><body><h1>Uşak Eşme Kamp ve Karavan Buluşması</h1><article><p>Tarih: 18 - 19 - 20 Eylül %(Y1)s</p><p>Yer: Eşme, Uşak</p><p>Karavancılar buluşuyor.</p></article></body></html>',
           "/haber-genel": "<html><body><h1>Yönetim Kurulu Toplantısı Yapıldı</h1><article>Toplantı geçen hafta yapıldı.</article></body></html>",
           "/agri-tirmanis": "<html><body><h1>Ağrı Dağı Zirve Tırmanışı 12-14 Temmuz %(Y1)s</h1><article>Kayıtlar açıldı.</article></body></html>",
           "/aidat": "<html><body><h1>Üyelik Aidatları Hakkında</h1><article>Aidat son ödeme tarihi 30 Haziran %(Y1)s olarak belirlenmiştir.</article></body></html>",
           "/kampta": "<html><body><h1>Kamp Hazırlığı Semineri</h1><article>Seminer 5 Mart %(Y1)s günü yapılacak.</article></body></html>",
           "/tag/kamp/": "<html><body><h1>Etiket 5 Mart %(Y1)s</h1></body></html>"},
    "tobb": {"/FuarTakvimi/%(Y)s": """<table><tr><th>Sıra</th><th>Fuar Adı</th><th>Başlangıç Tarihi</th><th>Bitiş Tarihi</th><th>Şehir</th><th>Fuar Merkezi</th></tr>
      <tr><td>1</td><td><a href="/Fuar/11">Karavanist İstanbul Uluslararası 7. Karavan ve Kamp Malzemeleri Fuarı</a></td><td>03.02.%(Y1)s</td><td>07.02.%(Y1)s</td><td>İSTANBUL</td><td>TÜYAP</td></tr>
      <tr><td>2</td><td><a href="/Fuar/12">Ankara 6. Kamp Karavan ve Doğa Sporları Fuarı</a></td><td>24.03.%(Y1)s</td><td>28.03.%(Y1)s</td><td>ANKARA</td><td></td></tr>
      <tr><td>3</td><td>Uluslararası Tekstil Makineleri Fuarı</td><td>10.03.%(Y1)s</td><td>13.03.%(Y1)s</td><td>İZMİR</td><td>Fuar İzmir</td></tr>
      <tr><td>4</td><td>Tarihsiz Karavan Fuarı</td><td>-</td><td>-</td><td>BURSA</td><td></td></tr></table>"""},
}
cur = {"site": "nomap", "B": ""}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        LOG.append(self.path); P = SITES[cur["site"]]
        if self.path not in P and "FuarTakvimi" in self.path: self.path = "/FuarTakvimi/%(Y)s"
        if self.path not in P: self.send_response(404); self.end_headers(); return
        Y = date.today().year
        body = (P[self.path] % {"B": cur["B"], "Y": Y, "Y1": Y + 1}) if ("%(B)s" in P[self.path] or "%(Y" in P[self.path]) else P[self.path]
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8" if self.path != "/sitemap.xml" else "application/xml"); self.end_headers(); self.wfile.write(body.encode())
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
B = f"http://127.0.0.1:{srv.server_address[1]}"; cur["B"] = B
def run_src(site, **kw):
    cur["site"] = site; LOG.clear()
    f = Fetcher(); f.deadline = time.time() + 60
    return crawl_source(Ctx(f, {"urls": {}, "cursor": 0}, f.deadline), {"name": "t", "type": "sitemap", "domain": B, "country": "TR", **kw})

print("1) sources.yml yazımı")
y = tempfile.mkdtemp() + "/s.yml"
open(y, "w").write('''defaults: {max_pages: 50}
sources:
  - biletinial.com
  - "https://www.bubilet.com.tr"
  - {name: tam, domain: etkinlik.io, country: TR}
  - {name: kapali, domain: "https://x.com", enabled: false}
  - {name: sayfalar, type: pages, urls: [cappadox.com, "https://zeytinlirock.com"]}
''')
s = {x["name"]: x for x in load_sources(y)}
check(set(s) == {"biletinial-com", "bubilet-com-tr", "tam", "sayfalar"}, f"düz adres satırları çalışır, www atılır, kapalı olan yok ({sorted(s)})")
check(s["biletinial-com"]["domain"] == "https://biletinial.com" and s["tam"]["domain"] == "https://etkinlik.io" and s["sayfalar"]["urls"][0] == "https://cappadox.com", "https:// yazılmadıysa otomatik tamamlanır")
check(s["biletinial-com"]["max_pages"] == 50 and s["biletinial-com"]["type"] == "sitemap", "varsayılanlar uygulanır")

print("2) site haritası olan site: yalnızca adres yeter")
ev, st = run_src("withmap")
check({e["title"] for e in ev} == {"Sitemap Trekking Turu"} and "/gizli/x" not in LOG, "robots/sitemap'ten etkinlik sayfası bulundu, etkinlik gibi görünmeyen adres indirilmedi")

print("3) site haritası OLMAYAN site: ana sayfadaki bağlantılar taranır")
ev, st = run_src("nomap")
check({e["title"] for e in ev} == {"Abant Doğa Yürüyüşü", "Yedigöller Kamp Şenliği", "Anasayfa Trekking Buluşması"}, "ana sayfanın kendi etkinliği + etkinlik bağlantıları okundu")
check("/hakkimizda" not in LOG and "ana sayfa" in st["note"], "etkinlik gibi görünmeyen bağlantı (/hakkimizda) indirilmedi; rapora not düştü")

print("4) hiçbir şey bulunamazsa")
ev, st = run_src("empty")
check(ev == [], "boş döner, çökmez (STATUS.md 3 tur sonra uyarır)")
ev, st = run_src("nomap", country="")
check(ev and all(e["location"]["country_code"] == "TR" for e in ev), "kaynakta ülke yazmasa da etkinlik adresindeki ülke (TR) kullanılır")
ev, st = run_src("nomap", no_homepage_fallback=True)
check(ev == [], "no_homepage_fallback: true ile yedek kapatılabilir")

print("5a) etkinlik işaretlemesi olmayan duyuru/blog siteleri (düz yazıdan tarih)")
ev, st = run_src("wp", text_dates=True, interest="camping")
by = {e["title"]: e for e in ev}
check(set(by) == {"Uşak Eşme Kamp ve Karavan Buluşması", "Ağrı Dağı Zirve Tırmanışı 12-14 Temmuz %d" % (date.today().year + 1), "Kamp Hazırlığı Semineri"},
      f"yalnızca kamp/doğa duyuruları alındı ({sorted(by)})")
e = by["Uşak Eşme Kamp ve Karavan Buluşması"]
check(e["schedule"]["start_date"] == f"{date.today().year + 1}-09-18" and e["schedule"]["end_date"] == f"{date.today().year + 1}-09-20", "'Tarih: 18 - 19 - 20 Eylül' -> 18–20 Eylül")
check(e["location"]["venue_name"] == "Eşme, Uşak" and e["location"]["city"] == "Uşak" and e["poster_url"] and e["classification"]["interest"] in ("camping", "caravan"), "'Yer:' satırından mekân/şehir, og:image afiş, kategori")
check("/tag/kamp/" not in LOG, "etiket/kategori sayfaları taranmadı")
check(by["Ağrı Dağı Zirve Tırmanışı 12-14 Temmuz %d" % (date.today().year + 1)]["classification"]["interest"] == "outdoor_sports", "başlıktaki tarih + dağcılık kelimesi -> outdoor_sports")

print("5) TOBB Fuar Takvimi (HTML tablosu)")
cur["site"] = "tobb"; LOG.clear(); f = Fetcher(); f.deadline = time.time() + 60
ev, st = crawl_source(Ctx(f, {"urls": {}, "cursor": 0}, f.deadline), {"name": "tobb", "type": "table", "url_template": B + "/FuarTakvimi/{year}", "years_ahead": 0, "country": "TR", "tz": "Europe/Istanbul"})
by = {e["title"]: e for e in ev}
check(len(ev) == 2 and all(e["classification"]["interest"] == "caravan" for e in ev), f"tablodan 2 karavan/kamp fuarı alındı, tekstil fuarı ve tarihsiz satır elendi ({[e['title'][:25] for e in ev]})")
k = by["Karavanist İstanbul Uluslararası 7. Karavan ve Kamp Malzemeleri Fuarı"]
check(k["schedule"]["start_date"] == f"{date.today().year + 1}-02-03" and k["schedule"]["end_date"] == f"{date.today().year + 1}-02-07", "başlangıç/bitiş tarihleri GG.AA.YYYY'den doğru çevrildi")
check(k["location"]["city"] == "İstanbul" and k["location"]["venue_name"] == "TÜYAP" and k["location"]["country_code"] == "TR", "BÜYÜK HARFLİ şehir 'İSTANBUL' -> 'İstanbul'; fuar merkezi ve ülke")
check(k["links"]["official_url"] == B + "/Fuar/11", "fuar sayfası bağlantısı mutlak adrese çevrildi")
print(f"\nTÜM KONTROLLER GEÇTİ ({ok})")
