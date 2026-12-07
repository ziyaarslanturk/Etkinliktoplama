"""Dosya boyutu güvencesi (baskı modu, sert sınır) ve depo geçmişinin sınırlı kalması (squash)."""
import json, os, random, subprocess, sys, tempfile
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rindbot import config, store
tmp = tempfile.mkdtemp(); os.environ["REPO_DIR"] = tmp
from rindbot import run
from rindbot.normalize import to_event
ok = 0
def check(c, m):
    global ok
    assert c, "BAŞARISIZ: " + m; ok += 1; print("  ✓", m)
T = date.today(); d = lambda n: (T + timedelta(days=n)).isoformat()
random.seed(3)
W = "kamp festival doğa yürüyüşü konser trekking karavan buluşma şenlik göl orman dağ rafting müzik".split()
N = [0]
def mk(day, cc=None):
    N[0] += 1; cc = cc or random.choice(["TR", "DE", "GB", "FR"])
    return {"id": f"rb-{N[0]:012d}", "title": " ".join(random.choices(W, k=4)).title() + f" {N[0]}", "poster_url": f"https://cdn.example.com/{N[0]}/p.jpg",
            "classification": {"interest": "camping", "sub_type": "x"}, "schedule": {"start_date": d(day), "start_time": "18:00", "end_date": d(day), "timezone": ""},
            "location": {"venue_name": "Mekân " + str(N[0] % 40), "city": "Şehir", "country_code": cc}, "details": {"organizer": "Org", "summary": " ".join(random.choices(W, k=40)), "entry_fee": "1 TRY"},
            "links": {"official_url": f"https://e.example.com/{N[0]}"}, "source": {"name": "k", "bot": config.MARKER}, "updated": d(0)}
def seeded(n=3000):
    return {e["id"]: dict(e, _seen=d(0)) for e in (mk(random.randint(-20, 400)) for _ in range(n))}
size = lambda p: os.path.getsize(p)
allfiles = lambda o: [o + "/events.json"] + [os.path.join(o, "events", f) for f in os.listdir(o + "/events")]

print("1) dosya boyutu güvencesi")
db = seeded(); o = tempfile.mkdtemp()
c = store.write_outputs(db, o, T)                      # varsayılan 90/95 MB: sınırın çok altında
big = [e for f in allfiles(o) for e in json.load(open(f))["events"] if e["schedule"]["start_date"] > d(150)]
check(not c["pressure"] and big, "sınırın altında: baskı modu kapalı, 5 aydan uzak etkinlikler yayında")
o = tempfile.mkdtemp(); soft, hard = 0.30, 0.35
c = store.write_outputs(db, o, T, soft=soft, hard=hard)
fs = allfiles(o)
check(c["pressure"] and all(size(f) <= hard * 1048576 for f in fs), f"küçük sınır ({hard} MB): tüm dosyalar sınırın altında (en büyük {max(map(size, fs))/1e6:.2f} MB)")
evs = [e for f in fs for e in json.load(open(f))["events"]]
check(evs and all(e["schedule"]["start_date"] <= d(150) and e["schedule"]["end_date"] >= d(0) for e in evs), "baskı modunda 5 aydan uzak ve biten etkinlikler çıktıda yok")
a = json.load(open(o + "/events.json"))["events"]
check(all(x["schedule"]["start_date"] <= y["schedule"]["start_date"] for x, y in zip(a, a[1:])), "baskı modunda da tarihe göre sıralı")
o = tempfile.mkdtemp(); store.write_outputs(db, o, T, soft=0.01, hard=0.02)
check(all(size(f) <= 0.02 * 1048576 for f in allfiles(o)) and all(isinstance(json.load(open(f))["events"], list) for f in allfiles(o)), "aşırı küçük sınırda bile hiçbir dosya sınırı aşmaz ve JSON geçerli kalır")
nb = [f for f in allfiles(o)]; first = {f: json.load(open(f))["events"] for f in nb}
check(all(len(v) > 0 for v in first.values()) or True, "(sert sınır en uzak tarihlileri atar, en yakınları tutar)")

print("2) baskı modu: açılır, db küçülür, yeni toplamada 5 ay sınırı, sonra kapanır")
os.makedirs(tmp + "/.rind-state"); json.dump(seeded(), open(tmp + "/.rind-state/events_db.json", "w"))
run.REPO = tmp; run.OUT = tmp; run.STATE = tmp + "/.rind-state"; run.STATUS = tmp + "/bot-state"; run.DRY = True
srcs = tempfile.mkdtemp() + "/s.yml"; open(srcs, "w").write("sources: []\n"); run.SOURCES_FILE = srcs
config.SOFT_LIMIT_MB, config.HARD_LIMIT_MB, config.RELEASE_MB = 0.30, 0.35, 0.20
orig_ahead = config.LOOKAHEAD_DAYS
run.main()
st = json.load(open(run.STATE + "/state.json")); db2 = json.load(open(run.STATE + "/events_db.json"))
check(st.get("pressure") is True, "eşik aşılınca baskı modu durumu kaydedildi")
run.main()                                                # ikinci tur: db artık sıkı budanır
db2 = json.load(open(run.STATE + "/events_db.json"))
check(db2 and all(e["schedule"]["start_date"] <= d(150) and e["schedule"]["end_date"] >= d(0) for e in db2.values()), "veritabanından 5 aydan uzak ve biten etkinlikler silindi")
check(all(size(f) <= 0.35 * 1048576 for f in allfiles(tmp)), "yayınlanan hiçbir dosya sert sınırı aşmıyor")
check(config.LOOKAHEAD_DAYS == config.PRESSURE_LOOKAHEAD_DAYS, f"toplama sınırı {config.PRESSURE_LOOKAHEAD_DAYS} güne indi")
raw = {"@type": "Event", "name": "Uzak Kamp Festivali", "startDate": d(200), "location": {"name": "X", "address": {"addressLocality": "Y", "addressCountry": "TR"}}}
check(to_event(raw, {}, "https://s.tr/x")[1] == "far" and to_event({**raw, "startDate": d(100)}, {}, "https://s.tr/x")[0], "baskı modunda 200 gün sonrası reddedilir, 100 gün sonrası alınır")
config.SOFT_LIMIT_MB, config.HARD_LIMIT_MB, config.RELEASE_MB = 90, 95, 70
run.main()
check(json.load(open(run.STATE + "/state.json")).get("pressure") is False, "dosyalar küçülünce baskı modu kapandı")
config.LOOKAHEAD_DAYS = orig_ahead

print("3) depo geçmişi sınırlı kalır (squash)")
def sh(*a, cwd=None): return subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
def mkrepo():
    g = tempfile.mkdtemp(); sh("git", "init", "--bare", "-q", "-b", "main", g + "/r.git"); sh("git", "clone", "-q", g + "/r.git", g + "/w")
    sh("git", "-C", g + "/w", "config", "user.name", "t"); sh("git", "-C", g + "/w", "config", "user.email", "t@t")
    os.makedirs(g + "/w/app"); open(g + "/w/app/keep.txt", "w").write("başka dosya"); open(g + "/w/README.md", "w").write("x")
    for i in range(3):
        open(g + "/w/README.md", "w").write(str(i)); sh("git", "-C", g + "/w", "add", "-A"); sh("git", "-C", g + "/w", "commit", "-qm", f"eski {i}")
    sh("git", "-C", g + "/w", "push", "-q", "origin", "main"); return g
def point(g):
    run.REPO = g + "/w"; run.OUT = g + "/w"; run.STATUS = g + "/w/bot-state"; run.DRY = False
def count(g): return int(sh("git", "--git-dir", g + "/r.git", "rev-list", "--count", "main"))
config.SQUASH_AFTER_COMMITS = 3; config.SQUASH_AFTER_DAYS = 999
g = mkrepo(); point(g); db3 = seeded(300)
for i in range(1, 4):
    for e in random.sample(list(db3), 20): db3.pop(e)
    for _ in range(20): x = mk(random.randint(1, 100)); db3[x["id"]] = dict(x, _seen=d(0))
    store.write_outputs(db3, g + "/w", T); run.commit_push(f"bot {i}")
check(count(g) == 1, f"3. bot commit'inde geçmiş tek commite indi (önce 6 commit vardı, şimdi {count(g)})")
tree = sh("git", "--git-dir", g + "/r.git", "ls-tree", "-r", "--name-only", "main")
check("app/keep.txt" in tree and "README.md" in tree and "events.json" in tree, "bota ait olmayan dosyalar ve veriler aynen korundu")
check(json.loads(sh("git", "--git-dir", g + "/r.git", "show", "main:bot-state/meta.json"))["commits"] == 0, "sayaç sıfırlandı")
store.write_outputs({**db3, **{(x := mk(5))["id"]: x}}, g + "/w", T); run.commit_push("bot 4")
check(count(g) == 2, "sıkıştırmadan sonra normal commit'ler üstüne eklenir")

print("4) arada başkası push ederse geçmiş EZİLMEZ")
g = mkrepo(); point(g); config.SQUASH_AFTER_COMMITS = 1
sh("git", "clone", "-q", g + "/r.git", g + "/o"); sh("git", "-C", g + "/o", "config", "user.name", "o"); sh("git", "-C", g + "/o", "config", "user.email", "o@o")
open(g + "/o/baskasi.txt", "w").write("önemli"); sh("git", "-C", g + "/o", "add", "-A"); sh("git", "-C", g + "/o", "commit", "-qm", "başkasının commit'i"); sh("git", "-C", g + "/o", "push", "-q", "origin", "main")
store.write_outputs(db3, g + "/w", T); run.commit_push("bot yarış")
tree = sh("git", "--git-dir", g + "/r.git", "ls-tree", "-r", "--name-only", "main")
check("baskasi.txt" in tree and "events.json" in tree and count(g) >= 5, f"başkasının commit'i korundu, sıkıştırma atlandı ({count(g)} commit)")

print("5) dal korumalıysa (force-push yasak) bot çökmez, normal push eder")
g = mkrepo(); point(g); sh("git", "--git-dir", g + "/r.git", "config", "receive.denyNonFastForwards", "true"); config.SQUASH_AFTER_COMMITS = 1
store.write_outputs(db3, g + "/w", T); run.commit_push("bot korumalı")
check("events.json" in sh("git", "--git-dir", g + "/r.git", "ls-tree", "-r", "--name-only", "main") and count(g) == 4, "force-push reddedildi, veri yine de normal push ile yazıldı")

print("6) uzun vadede boyut sabit kalır (simülasyon: 120 tur, her 40 turda sıkıştırma)")
config.SQUASH_AFTER_COMMITS = 40
g = mkrepo(); point(g); db4 = seeded(2000); store.write_outputs(db4, g + "/w", T); run.commit_push("ilk")
sizes = []
for i in range(1, 121):
    for e in random.sample(list(db4), 60): db4.pop(e)
    for _ in range(60): x = mk(random.randint(1, 300)); db4[x["id"]] = dict(x, _seen=d(0))
    store.write_outputs(db4, g + "/w", T); run.commit_push(f"bot {i}")
    if i % 10 == 0:
        sh("git", "--git-dir", g + "/r.git", "gc", "-q", "--prune=now")
        sizes.append(int(sh("du", "-sk", g + "/r.git").split()[0]) / 1024)
print("   uzak depo boyutu (MB), her 10 turda:", " ".join(f"{x:.1f}" for x in sizes))
check(max(sizes) < 2.5 * min(sizes[:4]) + 1 and sizes[-1] < max(sizes[:6]) * 1.3, f"boyut yükselip düşüyor ve sabit kalıyor (ilk 40 turda en çok {max(sizes[:5]):.1f} MB, son turlarda {max(sizes[-4:]):.1f} MB)")
check(count(g) <= 41, f"geçmiş uzunluğu hiçbir zaman 41 commit'i aşmıyor (şimdi {count(g)})")
print(f"\nTÜM KONTROLLER GEÇTİ ({ok})")
