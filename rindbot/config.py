"""Ayarlar. Hepsi ortam değişkeniyle ezilebilir."""
import os

UA = os.getenv("BOT_UA", "TrailoRindBot/1.0 (+https://github.com/ziyaarslanturk/Etkinliktoplama; camping app event feed; obeys robots.txt)")
OUT_DIR = os.getenv("OUT_DIR", ".")               # events.json ve events/ buraya yazılır (Pages kökü)
STATE_DIR = os.getenv("STATE_DIR", ".rind-state")      # büyük durum dosyaları: git'e DEĞİL, Actions önbelleğine gider
STATUS_DIR = os.getenv("STATUS_DIR", "bot-state")      # yalnızca küçük STATUS.md depoya yazılır
RUN_BUDGET_MIN = float(os.getenv("RUN_BUDGET_MIN", "300"))
CKPT_MIN = float(os.getenv("CKPT_MIN", "120"))         # bu kadar dakikada bir ara kayıt + commit (kısa turlarda yalnızca tur sonunda)
WORKERS = int(os.getenv("WORKERS", "10"))          # aynı anda en çok bu kadar kaynak (site) taranır
HOST_DELAY_S = float(os.getenv("HOST_DELAY_S", "1.5"))   # aynı siteye iki istek arası en az bekleme
MAX_BYTES = 4 * 1024 * 1024
REQ_TIMEOUT = (10, 25)

LOOKAHEAD_DAYS = int(os.getenv("LOOKAHEAD_DAYS", "400"))   # bundan uzaktaki etkinlik alınmaz
MAX_DURATION_DAYS = 60                                      # daha uzun süren "etkinlik" sezonluk ilandır
GRACE_DAYS = 7                                              # kaynakta görülmeyen etkinlik bu kadar gün kalır
REFETCH_DAYS = int(os.getenv("REFETCH_DAYS", "5"))          # bir sayfa en erken bu kadar günde bir yeniden indirilir
NOEVENT_RECHECK_DAYS = 14
DEFAULT_MAX_PAGES = int(os.getenv("DEFAULT_MAX_PAGES", "300"))   # bir kaynak için tur başına en çok sayfa
MAX_PER_COUNTRY = 1500
MAX_ALL = 4000
PER_COUNTRY_IN_ALL = 150                                    # events.json'da ülke başına en yakın N etkinlik
INCLUDE_OTHER = os.getenv("INCLUDE_OTHER", "0") == "1"      # 4 kategoriye girmeyen etkinlikler de alınsın mı
POSTER_MODE = os.getenv("POSTER_MODE", "link")              # link: afiş adresi saklanır (indirilmez)
MARKER = "trailo-rind-bot"

# --- dosya boyutu güvencesi (GitHub tek dosyayı 100 MB'da reddeder) ---
SOFT_LIMIT_MB = float(os.getenv("SOFT_LIMIT_MB", "90"))        # aşılırsa "baskı modu": 5 aydan uzak etkinlik alınmaz, geçmiş hemen silinir
HARD_LIMIT_MB = float(os.getenv("HARD_LIMIT_MB", "95"))        # hiçbir dosya bunu aşmaz (en uzak tarihli etkinlikler atılır)
RELEASE_MB = float(os.getenv("RELEASE_MB", "70"))              # baskı modu, tüm dosyalar bunun altına inince kapanır
PRESSURE_LOOKAHEAD_DAYS = 150                                  # ~5 ay

# --- depo geçmişi: sürekli büyümesin ---
SQUASH = os.getenv("SQUASH", "1") == "1"
SQUASH_AFTER_COMMITS = int(os.getenv("SQUASH_AFTER_COMMITS", "100"))   # bu kadar bot commit'inden sonra geçmiş tek commite indirilir
SQUASH_AFTER_DAYS = int(os.getenv("SQUASH_AFTER_DAYS", "30"))

# --- Browserless API ---
BROWSERLESS_TOKEN = os.getenv("BROWSERLESS_TOKEN", "2Vp2e4Mrah2STxP32bafd52556149d23aef8d4f646df4659d")
BROWSERLESS_ENDPOINT = os.getenv("BROWSERLESS_ENDPOINT", "https://production-sfo.browserless.io/content")
