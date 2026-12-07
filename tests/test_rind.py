"""Ağ gerektirmeyen uçtan uca test: yerel HTTP sunucusu sahte siteleri taklit eder."""
import json, os, re, subprocess, sys, tempfile, threading, time
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import yaml
from rindbot import config, run
from rindbot.store import jload

T = date.today()
d = lambda n: (T + timedelta(days=n)).isoformat()
c = lambda n: (T + timedelta(days=n)).strftime("%Y%m%d")
ok = 0
def check(cond, msg):
    global ok
    assert cond, "BAŞARISIZ: " + msg
    ok += 1; print("  ✓", msg)

PORT = [0]
LOG = []             # (zaman, yol)
HITS = {}
def ld(obj): return '<html><head><script type="application/ld+json">' + (obj if isinstance(obj, str) else json.dumps(obj)) + '</script></head><body>x</body></html>'
def ev(name, start, **kw):
    o = {"@context": "https://schema.org", "@type": "Event", "name": name, "startDate": start}; o.update(kw); return o
PLACE = lambda n, city, cc="TR": {"@type": "Place", "name": n, "address": {"@type": "PostalAddress", "addressLocality": city, "addressCountry": cc}}

def pages():
    B = f"http://127.0.0.1:{PORT[0]}"
    ev_urls = ["/etkinlik/kamp-festivali", "/etkinlik/trekking-uludag", "/event/konser-sezen", "/etkinlik/online-webinar", "/etkinlik/gecmis",
               "/private/etkinlik/gizli", "/etkinlik/tiyatro", "/etkinlik/bozuk-json", "/hakkimizda", "/etkinlik/mac", "/etkinlik/kamp-festivali-kopya",
               "/etkinlik/hata", "/etkinlik/gecici", "/etkinlik/almanya-fuari", "/etkinlik/og-afis"]
    P = {}
    P["/robots.txt"] = ("text/plain", f"User-agent: *\nDisallow: /private/\nSitemap: {B}/sitemap.xml\n")
    P["/sitemap.xml"] = ("application/xml", f'<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>{B}/sitemap-events.xml</loc></sitemap><sitemap><loc>{B}/sitemap-blog.xml</loc></sitemap></sitemapindex>')
    P["/sitemap-blog.xml"] = ("application/xml", f'<urlset><url><loc>{B}/blog/x</loc></url></urlset>')
    P["/sitemap-events.xml"] = ("application/xml", '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(f"<url><loc>{B}{u}</loc><lastmod>{d(0)}</lastmod></url>" for u in ev_urls) + f"<url><loc>{B}/etkinlik/2019/eski-sayfa</loc></url></urlset>")
    P["/etkinlik/kamp-festivali"] = ("text/html", ld(ev("Kazdağları Kamp Festivali 2026", d(20) + "T18:00:00+03:00", endDate=d(22) + "T12:00:00+03:00",
        eventAttendanceMode="https://schema.org/OfflineEventAttendanceMode", location=PLACE("Zeytinli Orman Kampı", "Edremit"),
        image={"@type": "ImageObject", "url": "/img/kamp.jpg"}, description="Doğa içinde müzik ve kamp.",
        offers={"@type": "Offer", "price": "250", "priceCurrency": "TRY", "url": "https://tickets.example/kamp"}, organizer={"@type": "Organization", "name": "Doğa Derneği"})))
    P["/etkinlik/kamp-festivali-kopya"] = ("text/html", ld(ev("Kazdağları Kamp Festivali", d(20) + "T18:00", location=PLACE("Zeytinli Orman Kampı", "Edremit"),
        description="Doğa içinde müzik, kamp, atölyeler ve çocuk etkinlikleri. Çadır alanı mevcuttur.")))
    P["/etkinlik/trekking-uludag"] = ("text/html", f'<html><body><div itemscope itemtype="https://schema.org/Event"><h1 itemprop="name">Uludağ Zirve Trekking Turu</h1><meta itemprop="startDate" content="{d(10)}T08:30"><div itemprop="location" itemscope itemtype="https://schema.org/Place"><span itemprop="name">Uludağ Milli Parkı</span><span itemprop="addressLocality">Bursa</span></div><img itemprop="image" src="/img/uludag.jpg"></div></body></html>')
    P["/event/konser-sezen"] = ("text/html", ld({"@context": "https://schema.org", "@graph": [{"@type": "WebSite", "name": "x"}, {"@type": ["Event", "MusicEvent"], "name": "Sezen Aksu Konseri", "startDate": d(30) + "T21:00:00",
        "location": "Harbiye Açıkhava, İstanbul", "image": ["/img/sezen.jpg"], "offers": [{"@type": "Offer", "price": 500, "priceCurrency": "TRY"}, {"@type": "Offer", "price": 300, "priceCurrency": "TRY"}]}]}))
    P["/etkinlik/online-webinar"] = ("text/html", ld(ev("Kamp Hazırlığı Webinarı", d(5) + "T20:00", eventAttendanceMode="https://schema.org/OnlineEventAttendanceMode", location={"@type": "VirtualLocation", "url": "https://zoom.example"})))
    P["/etkinlik/gecmis"] = ("text/html", ld(ev("Geçmiş Kamp Şenliği", d(-30), location=PLACE("X", "Y"))))
    P["/private/etkinlik/gizli"] = ("text/html", ld(ev("Gizli Kamp Etkinliği", d(9), location=PLACE("X", "Y"))))
    P["/etkinlik/tiyatro"] = ("text/html", ld({**ev("Hamlet", d(12), location=PLACE("Devlet Tiyatrosu", "Ankara")), "@type": "TheaterEvent"}))
    P["/etkinlik/mac"] = ("text/html", ld({**ev("Galatasaray - Fenerbahçe", d(8), location=PLACE("Stadyum", "İstanbul")), "@type": "SportsEvent"}))
    P["/etkinlik/bozuk-json"] = ("text/html", '<script type="application/ld+json">\n// yorum\n{"@type":"Event","name":"Kaçkar Ultra-Trail","startDate":"' + d(45) + '",/* x */ "location":{"@type":"Place","name":"Ayder","address":{"addressLocality":"Rize","addressCountry":"Türkiye"}},}\n</script>')
    P["/etkinlik/almanya-fuari"] = ("text/html", ld(ev("Wohnmobil Messe Hamburg", d(60) + "T10:00", location=PLACE("Messe Hamburg", "Hamburg", "Germany"), image="http://cdn.example/messe.jpg")))
    P["/etkinlik/og-afis"] = ("text/html", '<html><head><meta property="og:image" content="/img/og-afis.jpg"></head><body>' + ld(ev("Sapanca Göl Kampı Buluşması", d(18) + "T10:00", location=PLACE("Sapanca Gölü", "Sapanca"))) + '</body></html>')
    P["/etkinlik/gecici"] = ("flaky", ld(ev("Karavan Buluşması Eskişehir", d(15) + "T10:00", location=PLACE("Porsuk Parkı", "Eskişehir"))))
    P["/liste?page=1"] = ("text/html", ld({"@context": "https://schema.org", "@type": "ItemList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "item": ev("Kazdağları Kamp Festivali 2026", d(20) + "T18:00", url=B + "/etkinlik/kamp-festivali", location=PLACE("Zeytinli Orman Kampı", "Edremit"), image="https://cdn.example/kamp-big.jpg")},
        {"@type": "ListItem", "position": 2, "item": ev("Gece Yürüyüşü Polonezköy Ormanı", d(12) + "T19:00", location=PLACE("Polonezköy", "İstanbul"))}]}).replace("</body>", '<a href="/etkinlik/liste-detay">d</a></body>'))
    P["/etkinlik/liste-detay"] = ("text/html", ld(ev("Polonezköy Doğa Yürüyüşü", d(40) + "T09:00", location=PLACE("Polonezköy", "İstanbul"))))
    P["/takvim.ics"] = ("text/calendar", "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:1\r\nSUMMARY:Karavan Dostları Buluşması\r\nDTSTART;VALUE=DATE:" + c(25) + "\r\nDTEND;VALUE=DATE:" + c(27) +
        "\r\nLOCATION:Sapanca\\, Sakarya\\, Türkiye\r\nDESCRIPTION:Karavan ve kamp tutkunları\\n\r\n  buluşuyor.\r\nURL:http://127.0.0.1/ics-event\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nSUMMARY:Açık Hava Caz Konseri\r\nDTSTART;TZID=Europe/Istanbul:" + c(33) + "T200000\r\nDTEND;TZID=Europe/Istanbul:" + c(33) + "T230000\r\nLOCATION:Maçka Parkı\\, İstanbul\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
    P["/feed.xml"] = ("application/rss+xml", f"<rss><channel><item><title>x</title><link>{B}/etkinlik/rss-detay</link></item></channel></rss>")
    P["/etkinlik/rss-detay"] = ("text/html", ld(ev("Çoruh Rafting Şenliği", d(50) + "T10:00", location=PLACE("Yusufeli", "Artvin"))))
    return P

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        LOG.append((time.time(), self.path)); P = pages()
        key = self.path
        if key == "/etkinlik/hata": self.send_response(500); self.end_headers(); return
        if key not in P and key.split("?")[0] in P and "?" not in key: key = key.split("?")[0]
        if key not in P: self.send_response(404); self.end_headers(); return
        ctype, body = P[key]
        if ctype == "flaky":
            HITS[key] = HITS.get(key, 0) + 1
            if HITS[key] == 1: self.send_response(503); self.send_header("Retry-After", "1"); self.end_headers(); return
            ctype = "text/html"
        self.send_response(200); self.send_header("Content-Type", ctype + "; charset=utf-8"); self.end_headers(); self.wfile.write(body.encode("utf-8"))

srv = ThreadingHTTPServer(("127.0.0.1", 0), H); PORT[0] = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = f"http://127.0.0.1:{PORT[0]}"

tmp = tempfile.mkdtemp(); os.environ["REPO_DIR"] = tmp
config.HOST_DELAY_S = 0.05
import importlib; importlib.reload(run)
srcs = {"defaults": {"max_pages": 100}, "sources": [
    {"name": "t-sitemap", "type": "sitemap", "domain": B, "country": "TR", "tz": "Europe/Istanbul"},
    {"name": "t-list", "type": "list", "urls": [B + "/liste?page={page}"], "pages": 2, "link_regex": "/etkinlik/liste-detay", "country": "TR"},
    {"name": "t-ical", "type": "ical", "urls": [B + "/takvim.ics"], "country": "TR", "tz": "Europe/Istanbul"},
    {"name": "t-rss", "type": "rss", "urls": [B + "/feed.xml"], "country": "TR"},
    {"name": "t-kapali", "type": "sitemap", "domain": B, "enabled": False}]}
yaml.safe_dump(srcs, open(tmp + "/sources.yml", "w")); run.SOURCES_FILE = tmp + "/sources.yml"

# depoda önceden duran (bu bota ait olmayan) etkinlikler
os.makedirs(tmp + "/events")
foreign = lambda i, end: {"id": i, "title": "Eski Hat " + i, "classification": {"interest": "camping", "sub_type": "x"}, "schedule": {"start_date": d(7), "end_date": end, "start_time": ""},
                          "location": {"country_code": "TR", "city": "Muğla", "venue_name": ""}, "details": {}, "links": {}}
json.dump({"events": [foreign("old-1", d(8)), foreign("old-2", d(-5))]}, open(tmp + "/events.json", "w"))

def sh(*a, cwd=None): return subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True).stdout
g = tempfile.mkdtemp(); sh("git", "init", "--bare", "-b", "main", g + "/remote.git"); sh("git", "clone", g + "/remote.git", g + "/w")
sh("git", "-C", g + "/w", "config", "user.name", "t"); sh("git", "-C", g + "/w", "config", "user.email", "t@t")
tmp = g + "/w"; os.environ["REPO_DIR"] = tmp; importlib.reload(run); run.SOURCES_FILE = g + "/sources.yml"
yaml.safe_dump(srcs, open(g + "/sources.yml", "w"))
os.makedirs(tmp + "/events"); json.dump({"events": [foreign("old-1", d(8)), foreign("old-2", d(-5))]}, open(tmp + "/events.json", "w"))
sh("git", "-C", tmp, "add", "-A"); sh("git", "-C", tmp, "commit", "-m", "init"); sh("git", "-C", tmp, "push", "origin", "main")

print("1) ilk tur")
t0 = time.time(); run.main(); print(f"   ({time.time()-t0:.1f} sn)")
allj = jload(tmp + "/events.json", {}); tr = jload(tmp + "/events/TR.json", {}); de = jload(tmp + "/events/DE.json", {})
byt = lambda lst, s: [e for e in lst["events"] if s.lower() in e["title"].lower()]

def app_parse(o):   # Social.kt fromPipeline + parseFeed taklidi
    if not o.get("id") or not o.get("title") or not (o.get("schedule") or {}).get("start_date"): return None
    return o
check(all(app_parse(e) for e in allj["events"] + tr["events"] + de["events"]), "tüm kayıtlar uygulamanın ayrıştırıcısından geçer (id, title, start_date)")
check(all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["schedule"]["start_date"]) and (e["schedule"]["start_time"] == "" or re.fullmatch(r"\d{2}:\d{2}", e["schedule"]["start_time"])) for e in tr["events"]), "tarih YYYY-MM-DD, saat HH:MM ya da boş")
check(all(e["location"]["country_code"] == "TR" for e in tr["events"]) and len(tr["events"]) >= 9, f"events/TR.json: {len(tr['events'])} etkinlik, hepsi TR")
check(len(de["events"]) == 1 and de["events"][0]["classification"]["interest"] == "caravan", "Almanya etkinliği (adreste ülke) events/DE.json'a, caravan olarak")
check(any(e["id"] == "old-1" for e in tr["events"]) and not any(e["id"] == "old-2" for e in tr["events"]), "bota ait olmayan eski etkinlik korundu, süresi dolan atıldı")

print("2) sınıflandırma / ayıklama")
k = byt(tr, "Kamp Festivali")
check(len(k) == 1, "aynı etkinlik 3 kaynaktan gelse de tek kayıt (tekilleştirme)")
k = k[0]
check(k["classification"]["interest"] == "camping" and k["classification"]["sub_type"] == "festival", "Kamp Festivali -> camping/festival")
check(k["schedule"] == {"start_date": d(20), "start_time": "18:00", "end_date": d(22), "timezone": "Europe/Istanbul"}, "tarih/saat/bitiş duvar saati olarak doğru")
check(k["poster_url"] and k["poster_url"].startswith("https://"), "afiş adresi mutlak ve https")
check(k["details"]["entry_fee"] == "250 TRY" and k["links"]["ticket_or_register_url"] == "https://tickets.example/kamp" and k["details"]["organizer"] == "Doğa Derneği", "ücret, bilet bağlantısı, organizatör")
check(k["location"]["venue_name"] == "Zeytinli Orman Kampı" and k["location"]["city"] == "Edremit", "mekân ve şehir")
check(byt(tr, "Trekking")[0]["classification"] == {"interest": "outdoor_sports", "sub_type": "trekking"}, "microdata sayfası okundu -> outdoor_sports/trekking")
s = byt(tr, "Sezen")[0]; check(s["classification"]["interest"] == "music_nature" and s["details"]["entry_fee"] == "300 TRY" and s["location"]["city"] == "İstanbul", "konser -> music_nature, en düşük fiyat, şehir")
check(byt(tr, "Kaçkar")[0]["classification"]["sub_type"] == "running", "bozuk JSON-LD (yorum + sondaki virgül) kurtarıldı; 'Türkiye' ülke adı çözüldü")
check(byt(tr, "Rafting")[0]["classification"]["sub_type"] == "water_sports", "RSS -> sayfa -> etkinlik")
check(byt(tr, "Karavan Buluşması")[0]["classification"]["interest"] == "caravan", "503 sonrası yeniden deneme çalıştı")
check(byt(tr, "Polonezköy Doğa")[0] and byt(tr, "Gece Yürüyüşü"), "liste sayfası + takip edilen bağlantı")
ic = byt(tr, "Karavan Dostları")[0]; check(ic["schedule"]["start_date"] == d(25) and ic["schedule"]["end_date"] == d(26) and ic["location"]["city"] == "Sakarya", "ICS tüm-gün etkinlik (bitiş bir gün geri), şehir ayrıştı")
cz = byt(tr, "Caz Konseri")[0]; check(cz["schedule"]["start_time"] == "20:00" and cz["classification"]["interest"] == "music_nature", "ICS TZID saatli etkinlik")
for bad in ("Webinar", "Geçmiş", "Hamlet", "Galatasaray", "Gizli"):
    check(not byt(tr, bad), f"'{bad}' etkinliği alınmadı")

print("3) nezaket / robots")
paths = [p for _, p in LOG]
check(not any(p.startswith("/private") for p in paths), "robots.txt'in yasakladığı /private/ hiç istenmedi")
check("/blog/x" not in paths and "/hakkimizda" not in paths and "/etkinlik/2019/eski-sayfa" not in paths, "etkinlik olmayan / eski yıllı adresler indirilmedi")
ts = sorted(t for t, _ in LOG)
check(ts[-1] - ts[0] >= (len(ts) - 1) * config.HOST_DELAY_S * 0.85, f"{len(ts)} istek {ts[-1]-ts[0]:.2f} sn'ye yayıldı (en az {(len(ts)-1)*config.HOST_DELAY_S:.2f} sn gerekir)")
from rindbot.http import Fetcher
f = Fetcher(delay=0.05); out = []; lk = threading.Lock()
def w():
    f._wait("siteA", 0.05)
    with lk: out.append(time.time())
th = [threading.Thread(target=w) for _ in range(20)]
[t.start() for t in th]; [t.join() for t in th]
out.sort(); gaps = [b - a for a, b in zip(out, out[1:])]
check(min(gaps) >= 0.04, f"20 eşzamanlı iş parçacığı aynı siteye en az 0.05 sn arayla çıkar (en küçük {min(gaps):.3f})")
health = jload(tmp + "/.rind-state/health.json", {})
check(health["t-sitemap"]["last"]["errors"] >= 1 and health["t-sitemap"]["last"]["robots_blocked"] >= 1, "hatalar ve robots engeli raporlandı")
check("t-kapali" not in health, "enabled:false kaynak taranmadı")
check(os.path.exists(tmp + "/bot-state/STATUS.md"), "STATUS.md yazıldı")

print("4) git")
log = sh("git", "--git-dir", g + "/remote.git", "log", "--oneline", "main")
check("etkinlikler güncellendi" in log, "sonuçlar uzak depoya commit edildi")
tree = sh("git", "--git-dir", g + "/remote.git", "ls-tree", "-r", "--name-only", "main")
check("events.json" in tree and "events/TR.json" in tree and "events/DE.json" in tree and "bot-state/STATUS.md" in tree, "events.json, events/TR.json, events/DE.json ve STATUS.md depoda")
check(".rind-state" not in tree, "büyük durum dosyaları (.rind-state) git'e girmedi (Actions önbelleğinde kalır)")

print("5) ikinci tur: gereksiz indirme yok")
LOG.clear(); n_before = len(log.splitlines()); run.main()
paths = [p for _, p in LOG]
check(not [p for p in paths if p.startswith(("/etkinlik/", "/event/"))], "zaten okunan etkinlik sayfaları yeniden indirilmedi")
last = sh("git", "--git-dir", g + "/remote.git", "log", "-1", "--name-only", "--format=", "main").split()
check(not any(f.startswith("events") for f in last), f"etkinlikler değişmediyse events dosyaları yeniden commit edilmedi (son commit: {last})")

print("5b) yenileme: sayfalar yeniden okunsa da dosyalar değişmez")
og = byt(jload(tmp + "/events/TR.json", {}), "Sapanca Göl")
check(og and og[0]["poster_url"] == f"https://127.0.0.1:{PORT[0]}/img/og-afis.jpg", "JSON-LD'de afiş yoksa sayfanın og:image'ı kullanıldı")
config.REFETCH_DAYS = 0; LOG.clear(); run.main()
check(len([p for _, p in LOG if p.startswith("/etkinlik/")]) > 5, "zorunlu yenilemede sayfalar gerçekten yeniden indirildi")
last = sh("git", "--git-dir", g + "/remote.git", "log", "-1", "--name-only", "--format=", "main").split()
check(not any(f.startswith("events") for f in last), f"aynı bilgi yeniden okununca events dosyaları değişmedi (son commit: {last})")
config.REFETCH_DAYS = 5

print("6) kaynak çökerse veri kaybolmaz")
srv.shutdown(); srv.server_close()
before = len(jload(tmp + "/events/TR.json", {})["events"])
run.main()
check(len(jload(tmp + "/events/TR.json", {})["events"]) == before, "site kapalıyken tur çökmedi, mevcut etkinlikler korundu (7 gün tolerans)")
db = jload(tmp + "/.rind-state/events_db.json", {})
old = (T - timedelta(days=9)).isoformat()
for e in db.values():
    if not e.get("_foreign"): e["_seen"] = old
json.dump(db, open(tmp + "/.rind-state/events_db.json", "w"))
run.main()
check(len(jload(tmp + "/events/TR.json", {})["events"]) <= 1 and any(e["id"] == "old-1" for e in jload(tmp + "/events/TR.json", {})["events"]), "7 gündür görünmeyen bot etkinlikleri yayından kalktı, eski hat etkinliği kaldı")
print(f"\nTÜM KONTROLLER GEÇTİ ({ok})")
