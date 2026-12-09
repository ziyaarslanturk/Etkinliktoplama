"""Kaynak denemek için: python -m rindbot.check <URL>   |   --source <ad>   |   --domain <site-adresi> [--country TR]
URL verilirse sayfadan çıkan ham etkinlikleri ve uygulamaya yazılacak hâlini gösterir (robots.txt'e uyar)."""
import json
import sys
import time

from .classify import classify
from .crawl import Ctx, crawl_source
from .extract import events_from_html
from .http import Fetcher
from .normalize import to_event
from .run import load_sources


def main(argv):
    f = Fetcher()
    if len(argv) >= 2 and argv[0] == "--source":
        srcs = load_sources(only=[argv[1].lower()])
        if not srcs:
            print("kaynak bulunamadı:", argv[1]); return 1
        f.deadline = time.time() + 600
        evs, st = crawl_source(Ctx(f, {"urls": {}, "cursor": 0}, f.deadline), srcs[0])
        print(json.dumps(st, ensure_ascii=False, indent=1))
        for e in evs[:15]:
            print(f"- {e['schedule']['start_date']} {e['schedule']['start_time']:5} [{e['classification']['interest']}/{e['classification']['sub_type']}] "
                  f"{e['title']} — {e['location']['city']} {e['location']['country_code']} poster={'var' if e['poster_url'] else 'yok'}")
        print(f"toplam {len(evs)} etkinlik")
        return 0
    if argv and argv[0] == "--domain":
        cc = argv[argv.index("--country") + 1] if "--country" in argv else ""
        src = {"name": "check", "type": "sitemap", "domain": argv[1] if argv[1].startswith("http") else "https://" + argv[1], "country": cc, "max_pages": 25}
        f.deadline = time.time() + 600
        evs, st = crawl_source(Ctx(f, {"urls": {}, "cursor": 0}, f.deadline), src)
        print(json.dumps(st, ensure_ascii=False, indent=1))
        for e in evs[:15]:
            print(f"- {e['schedule']['start_date']} [{e['classification']['interest']}] {e['title']} — {e['location']['city']} {e['location']['country_code']}")
        print(f"toplam {len(evs)} etkinlik (ilk 25 sayfa denendi)")
        return 0
    if not argv:
        print(__doc__); return 1
    url, cc = argv[0], (argv[argv.index("--country") + 1] if "--country" in argv else "")
    r = f.get(url)
    if r is None:
        print("indirilemedi (robots.txt engelliyor ya da sunucu yanıt vermedi)"); return 1
    raws, _ = events_from_html(r.text, r.url)
    print(f"HTTP {r.status}, {len(raws)} ham etkinlik bulundu")
    for raw in raws[:10]:
        ev, why = to_event(raw, {"name": "check", "country": cc, "tz": ""}, r.url)
        print("-", raw.get("name"), "|", raw.get("startDate"), "->", why)
        if ev:
            print(json.dumps(ev, ensure_ascii=False, indent=1))
        else:
            print("   sınıf:", classify(str(raw.get("name")), str(raw.get("description") or "")))
    return 0


if __name__ == "__main__":
    import sys as _s
    _s.exit(main(_s.argv[1:]))
