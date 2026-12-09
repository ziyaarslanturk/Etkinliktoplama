"""Ana döngü: kaynakları paralel tarar, etkinlikleri birleştirir, events.json + events/XX.json yazar, git'e işler."""
import concurrent.futures as cf
import datetime as dt
import os
import re
import signal
import subprocess
import time
import traceback

from urllib.parse import urlsplit

import yaml

from . import config
from .crawl import Ctx, crawl_source
from .http import Fetcher
from .store import import_existing, jload, jsave, prune_db, update_db, write_outputs

REPO = os.path.abspath(os.getenv("REPO_DIR", "."))
OUT = os.path.join(REPO, config.OUT_DIR)
STATE = os.path.join(REPO, config.STATE_DIR)
STATUS = os.path.join(REPO, config.STATUS_DIR)
SOURCES_FILE = os.getenv("SOURCES_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sources.yml"))
ONLY = [x.strip().lower() for x in os.getenv("ONLY", "").split(",") if x.strip()]
DRY = os.getenv("DRY", "0") == "1"


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def _url(u):
    u = str(u).strip()
    return u if u.startswith(("http://", "https://")) else "https://" + u


def _name_of(u):
    host = urlsplit(_url(u)).netloc.lower()
    return re.sub(r"[^a-z0-9]+", "-", host[4:] if host.startswith("www.") else host).strip("-")


def load_sources(path=None, only=None):
    """sources.yml: her satır ya tam tanım ya da yalnızca site adresi (- biletinial.com)."""
    cfg = yaml.safe_load(open(path or SOURCES_FILE, encoding="utf-8")) or {}
    defaults = cfg.get("defaults", {})
    out = []
    for s in cfg.get("sources", []):
        if isinstance(s, str):
            s = {"name": _name_of(s), "domain": s}
        s = {**defaults, **s}
        for k in ("domain", "url", "url_template"):
            if s.get(k):
                s[k] = _url(s[k])
        if s.get("urls"):
            s["urls"] = [_url(u) for u in s["urls"]]
        if not s.get("name") or not (s.get("domain") or s.get("url") or s.get("urls") or s.get("url_template")):
            continue
        if only:
            if s["name"].lower() not in only:
                continue
        elif s.get("enabled", True) is False:
            continue
        s.setdefault("type", "sitemap")
        out.append(s)
    return out


# ------------------------------------------------------------------ git
def git(*args, check=True):
    r = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()[:300]}")
    return r


def _squash(branch, msg):
    """Depo geçmişini TEK commite indirir (dosyalar aynen kalır). Güvenli: arada başkası push ettiyse yapmaz."""
    parent = git("rev-parse", "HEAD~1", check=False)
    out = git("ls-remote", "origin", f"refs/heads/{branch}", check=False).stdout.split()
    remote_tip = out[0] if out else ""
    if parent.returncode or not remote_tip or parent.stdout.strip() != remote_tip:
        log("  . geçmiş sıkıştırma atlandı (uzak dal bizim commit'imizin üstünde değil)")
        return False
    tree = git("rev-parse", "HEAD^{tree}").stdout.strip()
    new = git("commit-tree", tree, "-m", msg).stdout.strip()      # ebeveynsiz, aynı dosya ağacı
    r = git("push", f"--force-with-lease=refs/heads/{branch}:{remote_tip}", "origin", f"{new}:refs/heads/{branch}", check=False)
    if r.returncode:
        log("  ! geçmiş sıkıştırma push'u reddedildi (dal korumalı olabilir):", r.stderr.strip()[:160])
        return False
    git("reset", "--soft", new, check=False)
    log("  geçmiş tek commite indirildi")
    return True


def commit_push(msg):
    if DRY or not os.path.isdir(os.path.join(REPO, ".git")):
        return
    git("config", "user.name", "trailo-rind-bot", check=False)
    git("config", "user.email", "trailo-rind-bot@users.noreply.github.com", check=False)
    paths = [os.path.relpath(os.path.join(OUT, "events.json"), REPO), os.path.relpath(os.path.join(OUT, "events"), REPO),
             os.path.relpath(STATUS, REPO)]
    for pth in paths:                              # tek tek ekle: biri yoksa diğerleri yine de eklensin
        if os.path.exists(os.path.join(REPO, pth)):
            git("add", "-A", "--", pth, check=False)
    if git("diff", "--cached", "--quiet", check=False).returncode == 0:
        return
    meta_path = os.path.join(STATUS, "meta.json")
    today = dt.date.today()
    meta = jload(meta_path, {"commits": 0, "since": today.isoformat()})
    meta["commits"] = meta.get("commits", 0) + 1
    try:
        age = (today - dt.date.fromisoformat(meta.get("since", today.isoformat()))).days
    except ValueError:
        age = 0
    squash = config.SQUASH and (meta["commits"] >= config.SQUASH_AFTER_COMMITS or age >= config.SQUASH_AFTER_DAYS)
    if squash:
        meta = {"commits": 0, "since": today.isoformat()}
    jsave(meta_path, meta)
    git("add", "-A", "--", os.path.relpath(meta_path, REPO), check=False)
    git("commit", "-m", msg)
    branch = os.getenv("TARGET_BRANCH") or git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if squash and _squash(branch, f"bot: geçmiş sıkıştırıldı ({today.isoformat()}); güncel veriler tek committe"):
        return
    for _ in range(4):
        if git("push", "origin", f"HEAD:{branch}", check=False).returncode == 0:
            log("  push tamam")
            return
        if git("pull", "--rebase", "--autostash", "origin", branch, check=False).returncode:
            git("rebase", "--abort", check=False)
            time.sleep(15)
    log("  ! push başarısız; veri diskte, sonraki turda yeniden denenecek")


# ------------------------------------------------------------------ durum / rapor
def prune_urls(state, today):
    cut_t = time.time() - 75 * 86400
    cut_x = (today - dt.timedelta(days=30)).isoformat()
    state["urls"] = {u: v for u, v in state["urls"].items() if v.get("t", 0) > cut_t and not (v.get("x") and v["x"] < cut_x)}


def write_status(health, counts, started):
    rows = ["| Kaynak | Sayfa | Ham | Etkinlik | Hata | Robots | Not |", "|---|---|---|---|---|---|---|"]
    bad = []
    for name, h in sorted(health.items()):
        d = h.get("last", {})
        rows.append(f"| {name} | {d.get('fetched', 0)} | {d.get('raw', 0)} | {d.get('kept', 0)} | {d.get('errors', 0)} | "
                    f"{d.get('robots_blocked', 0)} | {d.get('note', '')} |")
        if h.get("zero_runs", 0) >= 3:
            bad.append(f"- **{name}**: {h['zero_runs']} turdur hiç etkinlik üretmedi (adres/yapı değişmiş olabilir veya robots engelliyor)")
    txt = ["# Rind bot durumu", "", f"- Son çalışma: {dt.datetime.utcnow():%Y-%m-%d %H:%M} UTC ({(time.time() - started) / 60:.0f} dk)",
           f"- Yayınlanan etkinlik: {counts.get('total', 0)} ({counts.get('countries', 0)} ülke); events.json: {counts.get('all', 0)}", ""]
    if bad:
        txt += ["## Dikkat", *bad, ""]
    txt += ["## Kaynaklar", *rows]
    os.makedirs(STATUS, exist_ok=True)
    path, body = os.path.join(STATUS, "STATUS.md"), "\n".join(txt) + "\n"
    try:                                      # yalnızca saat değiştiyse dosyaya dokunma (gereksiz commit olmasın)
        old = open(path, encoding="utf-8").read()
        strip = lambda t: "\n".join(l for l in t.splitlines() if not l.startswith("- Son çalışma"))
        if strip(old) == strip(body):
            return
    except OSError:
        pass
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)


def _term(*_):
    raise KeyboardInterrupt()


def main():
    try:
        signal.signal(signal.SIGTERM, _term)
    except (ValueError, OSError):
        pass
    started = time.time()
    deadline = started + config.RUN_BUDGET_MIN * 60
    today = dt.date.today()
    srcs = load_sources(only=ONLY)
    state = jload(os.path.join(STATE, "state.json"), {"urls": {}, "cursor": 0})
    state.setdefault("urls", {})
    db = jload(os.path.join(STATE, "events_db.json"), {})
    health = jload(os.path.join(STATE, "health.json"), {})
    if state.get("pressure"):
        config.LOOKAHEAD_DAYS = min(config.LOOKAHEAD_DAYS, config.PRESSURE_LOOKAHEAD_DAYS)
        log("baskı modu AÇIK: 5 aydan uzak etkinlik alınmıyor")
    if not db:
        log(f"depodaki mevcut etkinlikler içe aktarıldı: {import_existing(OUT, db, today)}")
    if srcs:                                   # her tur farklı kaynaktan başla: yavaş kaynaklar diğerlerini aç bırakmasın
        k = state.get("cursor", 0) % len(srcs)
        srcs = srcs[k:] + srcs[:k]
        state["cursor"] = state.get("cursor", 0) + 3
    log(f"{len(srcs)} kaynak taranacak")

    fetcher = Fetcher()
    fetcher.deadline = deadline - 120          # son yazma için 2 dk pay
    ctx = Ctx(fetcher, state, fetcher.deadline, today)
    counts, last_ckpt = {}, time.time()

    def save_all(msg=None):
        pressure = state.get("pressure", False)
        prune_urls(state, today)
        prune_db(db, today, strict=pressure, max_ahead=config.PRESSURE_LOOKAHEAD_DAYS if pressure else None)
        c = write_outputs(db, OUT, today)
        counts.update(c)
        if c["pressure"] and not state.get("pressure"):
            log(f"  ! dosya {config.SOFT_LIMIT_MB:.0f} MB'ı aştı: BASKI MODU açıldı (5 aydan uzak etkinlik alınmaz, biten etkinlik hemen silinir)")
            state["pressure"] = True
            config.LOOKAHEAD_DAYS = min(config.LOOKAHEAD_DAYS, config.PRESSURE_LOOKAHEAD_DAYS)
        elif not c["pressure"] and state.get("pressure") and c["max_bytes"] < config.RELEASE_MB * 1048576:
            log("  baskı modu kapandı")
            state["pressure"] = False
        jsave(os.path.join(STATE, "state.json"), state)
        jsave(os.path.join(STATE, "events_db.json"), db)
        jsave(os.path.join(STATE, "health.json"), health, indent=1)
        write_status(health, counts, started)
        if msg:
            commit_push(f"{msg} ({counts.get('total', 0)} etkinlik, {counts.get('countries', 0)} ülke)")

    ex = cf.ThreadPoolExecutor(max_workers=max(1, config.WORKERS))
    try:
        futs = {ex.submit(crawl_source, ctx, s): s for s in srcs}
        for fut in cf.as_completed(futs):
            s = futs[fut]
            try:
                events, st = fut.result()
            except Exception as e:
                events, st = [], {"name": s["name"], "note": f"hata: {type(e).__name__}", "kept": 0}
            update_db(db, events, today)
            h = health.setdefault(s["name"], {"zero_runs": 0})
            h["last"] = st
            h["zero_runs"] = 0 if st.get("kept", 0) else h.get("zero_runs", 0) + 1
            log(f"  {s['name']}: sayfa {st.get('fetched', 0)}, ham {st.get('raw', 0)}, etkinlik {st.get('kept', 0)}, hata {st.get('errors', 0)}"
                + (f", robots {st['robots_blocked']}" if st.get("robots_blocked") else "") + (f" [{st['note']}]" if st.get("note") else ""))
            if time.time() - last_ckpt > config.CKPT_MIN * 60:
                last_ckpt = time.time()
                save_all("bot: ara kayıt")
        save_all("bot: etkinlikler güncellendi")
    except KeyboardInterrupt:
        fetcher.deadline = 1.0
        log("iptal sinyali: veri kaydediliyor")
        save_all("bot: iptal sonrası kayıt")
    except Exception:
        log("KRİTİK HATA\n" + traceback.format_exc())
        try:
            save_all("bot: hata sonrası kayıt")
        except Exception:
            log(traceback.format_exc())
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    log(f"bitti: {counts}")


if __name__ == "__main__":
    main()
