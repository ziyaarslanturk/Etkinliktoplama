# Rind etkinlik botu

Kamp / karavan / açık hava / konser-festival etkinliklerini **API anahtarı kullanmadan**, herkese açık web
sayfalarından toplar ve uygulamanın Rind menüsünün okuduğu dosyalara yazar:

```
events.json            -> ülke seçilmediğinde (her ülkeden en yakın 150 etkinlik, en çok 4000)
events/TR.json ...     -> ülke seçilince yalnızca o ülkenin dosyası (en çok 1500)
```
Uygulamada hiçbir şey değişmez: `https://ziyaarslanturk.github.io/Etkinliktoplama/` adresinden bu dosyalar okunur,
kategori ve ülke süzmesi zaten uygulamada yapılıyor.

## Kurulum (Etkinliktoplama deposu)
1. Bu klasörün içeriğini depo köküne koyun (`rindbot/`, `sources.yml`, `requirements.txt`, `.github/`, `tests/`, `.gitignore`).
2. Settings → Actions → General → **Workflow permissions: Read and write**.
3. **Settings → Pages → Source: "Deploy from a branch" → Branch: `main` / `(root)` → Save.** Pages kapalıysa uygulama `github.io` adresinden veri okuyamaz
   (iş akışı "repository does not have a GitHub Pages site" uyarısı verir). Ücretsiz planda Pages yalnızca **public** depoda çalışır.
   Kaynak olarak `/docs` seçerseniz Settings → Variables'a `RIND_OUT_DIR = docs` ekleyin.
4. Actions → *rind-events* → Run workflow. İlk denemede `only=biletinial,visitscotland` ve `dry=1` yazın (commit atmaz).
   Bitince log'da her kaynağın kaç sayfa/etkinlik ürettiği görünür.
5. Sorun yoksa `only` boş, `dry=0` ile çalıştırın. Bundan sonra 6 saatte bir kendiliğinden çalışır.
6. Sonuç raporu: `bot-state/STATUS.md` (hangi kaynak kaç etkinlik üretti, hangisi hiç üretmedi).

Depoda daha önce başka bir sistemin yazdığı etkinlikler varsa ilk turda içe alınır; süresi dolana kadar korunur.

## Nasıl çalışır
- **Kaynaklar** `sources.yml` içinde. `type: sitemap` ile yalnızca alan adı vermeniz yeter: bot robots.txt ve sitemap.xml'den
  etkinlik sayfalarını kendisi bulur. Ayrıca `list` (liste sayfaları), `pages`, `ical` (.ics takvim), `rss` türleri var.
- **Okuma:** sayfalardaki schema.org `Event` işaretlemesi (JSON-LD, microdata), ICS ve OpenGraph. Çoğu bilet/etkinlik sitesi,
  arama motorları için bu işaretlemeyi zaten yayınlar; bu yüzden siteye özel kod gerekmez. Bozuk JSON-LD (yorum, sondaki virgül) kurtarılır.
- **Alanlar:** başlık, afiş (`poster_url`, adres saklanır, görsel indirilmez), tarih, saat (yerel duvar saati), bitiş,
  mekân, şehir, ülke, organizatör, açıklama (≤300 karakter), ücret, bilet bağlantısı, kaynak sayfa bağlantısı.
- **Kategori** (uygulamadaki dört Rind kategorisi): `camping`, `caravan`, `outdoor_sports` (trekking, tırmanış, su sporları,
  bisiklet, kış sporları, koşu, balıkçılık, hava sporları), `music_nature` (konser, festival). Çok dilli anahtar kelimeler
  (tr, en, de, ru, ar + fr/es/it/nl/sv). Tiyatro, spor müsabakası, online etkinlik, süresi geçmiş, 60 günden uzun süren ilanlar alınmaz.
  Tüm etkinlikleri istiyorsanız `INCLUDE_OTHER=1`.
- **Tekilleştirme:** aynı etkinlik birden çok siteden gelirse (ülke + gün + benzer başlık) tek kayıtta birleşir; afiş ve en uzun açıklama korunur.
- **Standartlaştırma:** tarih `YYYY-MM-DD`, saat `HH:MM` (kaynaktaki yerel saat), ülke ISO-2, kategori sabit liste, ücret `250 TRY` / `Free`.
  Şehir, mekân ve organizatör adı farklı yazılsa da (`Istanbul`/`İstanbul`/`ISTANBUL`, `Dernek A.Ş.`) en yaygın yazıma indirilir; `A.Ş., Ltd., GmbH, e.V.` gibi şirket ekleri atılır.
- **Afiş:** etkinlik işaretlemesindeki görsel, yoksa sayfanın `og:image`'ı. Logo/yer tutucu/svg/data: görseller elenir, `http` -> `https` yapılır.
  Görsel indirilmez, adres saklanır; adresin canlı olduğu veya hotlink'e izin verdiği kontrol edilmez.
- **İptal/ertelenen** (`eventStatus`) etkinlikler alınmaz. **Tarihi geçen** etkinlikler hiç yayınlanmaz (uygulama da göstermez).
- **Ülke:** etkinliğin adresinden; yoksa kaynağın `country` değeri; o da yoksa alan adı uzantısından. Ülkesi bulunamayan etkinlik yazılmaz.

## Kamp / karavan / dağcılık / doğa sporları odağı
- `sources.yml`'nin başındaki bölüm bu konuya ayrılmıştır (~45 kaynak): UKKF, dağcılık federasyonları ve kulüpleri (AT, CH, IT, FR, ES, NO, SE, SI, HR, PL, CZ, GB, US, CA, NZ),
  kamp/karavan kulüpleri ve fuarları, dağ filmi festivalleri, patika koşuları, TOBB Fuar Takvimi.
- **Düz yazıdan okuma (`text_dates: true`):** bu sitelerin çoğunda etkinlik işaretlemesi yoktur. Bot `Tarih:` satırından, başlıktan ya da gövdeden
  tarihi çıkarır (`18-19-20 Eylül`, `3-11 Ekim 2027`, `October 3-5`, `3.-5. Oktober`, `dal 24 al 27 settembre`, `03.02.2027`), `Yer:` satırından mekânı, `og:image`'dan afişi alır.
  Tarih yalnızca gövdedeyse ve başlıkta kamp/doğa kelimesi yoksa etkinlik **alınmaz** (üyelik aidatı duyurusu gibi yazılar elenir).
- **`type: table`:** HTML tablosundan etkinlik (TOBB Fuar Takvimi). **Ana sayfa yedeği:** site haritası yoksa ana sayfadaki bağlantılar izlenir.
- Aynı etkinliğin dil kopyaları (aynı afiş+tarih ya da aynı gün/saat/mekân) tek kayıtta birleşir.

## Ne sıklıkla çalışır / depo büyümesi
- 6 saatte bir (UTC 00:23, 06:23, 12:23, 18:23); GitHub bazen birkaç dakika-saat geciktirir. Tur, tüm kaynaklar bitince kapanır (genelde dakikalar-onlarca dakika; üst sınır 5 saat).
- Bir kaynaktan tur başına en çok 300 yeni/yenilenen sayfa okunur; büyük sitelerin birikmiş sayfaları birkaç günde taranır.
- Dosyalar yalnızca **içerik değişince** yeniden yazılır ve commit edilir. Çalışma ağacı sınırlıdır (ülke başına ≤1500, events.json ≤4000 etkinlik; biten etkinlik silinir).
- Ölçüm (5200 etkinlik, 15 ülke, her turda %3 değişim): çalışma ağacı ≈ 8,5 MB, her commit ≈ 0,1 MB; yıllık geçmiş büyümesi ≈ 100–300 MB.
  GitHub'ın kesin sınırı yok, öneri depo < 1 GB (5 GB'ın üstü uyarı); tek dosya 100 MB üstü reddedilir. Bot otomatik geçmiş temizliği yapmaz.

## Boyut güvenceleri
- **Tek dosya sınırı:** hiçbir çıktı dosyası `HARD_LIMIT_MB` (95 MB) üstüne yazılmaz; GitHub 100 MB'ta reddeder. Normalde dosyalar birkaç MB'tır (ülke ≤1500, events.json ≤4000 etkinlik).
- **Baskı modu:** bir dosya `SOFT_LIMIT_MB` (90 MB) aşarsa bot 5 aydan (150 gün) uzak etkinlik **almayı** bırakır, tarihi geçen etkinliği **hemen** siler
  (normalde 1 gün tolerans var) ve veritabanından da temizler. Tüm dosyalar `RELEASE_MB` (70 MB) altına inince mod kapanır.
  Yine de sığmazsa en uzak tarihli etkinlikler sırayla atılır; sınır hiçbir koşulda aşılmaz.
- **Depo geçmişi sınırlı kalır:** bot, `SQUASH_AFTER_COMMITS` (100) bot commit'inden ya da `SQUASH_AFTER_DAYS` (30) günden sonra geçmişi **tek commite** indirir
  (dosyaların hepsi aynen kalır; yalnızca eski sürümler silinir). Böylece depo boyutu testere dişi gibi inip çıkar, sürekli büyümez.
  Güvenlik: arada başka biri push ettiyse sıkıştırma yapılmaz (`--force-with-lease`); dal korumalıysa (force-push yasak) normal push ile devam eder.
  Kapatmak için `SQUASH=0`. Sayaç `bot-state/meta.json` içindedir.
- GitHub eski nesneleri kendi çöp toplama düzeninde siler; Settings'teki boyut göstergesi birkaç gün gecikmeyle düşebilir.

## Nezaket ve kurallar
- robots.txt'e uyar (Disallow ve Crawl-delay); robots.txt alınamazsa o siteye dokunmaz.
- Aynı siteye en çok 1,5 sn'de bir istek, hata/429'da geri çekilir, bir kaynak tur başına en çok 300 sayfa.
- Okunan sayfa 5 gün (etkinlik geçmişte kaldıysa hiç) yeniden indirilmez; etkinlik içermeyen sayfa 14 gün sonra tekrar bakılır.
- Büyük bilet platformları (Eventbrite, Ticketmaster, Meetup, Songkick, Bandsintown, Eventim…) `sources.yml`'de **kapalı**: kullanım
  koşulları otomatik veri toplamayı kısıtlıyor. Açmadan önce koşullarını kontrol edin.
- Afiş telif hakkı organizatöre aittir; bot yalnızca adresini saklar (afiş kaynak sitede kalır, uygulama oradan yükler).

## Dayanıklılık
- Bir site çökerse/engellerse etkinlikleri 7 gün yayında kalır; tur çökmez, diğer kaynaklar sürer.
- Durum (okunan sayfalar, veritabanı) git'e değil GitHub Actions önbelleğine yazılır; depoya yalnızca `events*` ve `bot-state/STATUS.md` commit edilir.
  Önbellek kaybolursa tek sonuç, sayfaların yeniden okunmasıdır.
- İçerik değişmediyse dosyalar yeniden yazılmaz (gereksiz commit yok). GitHub iptali/çökme durumunda veri kaydedilir.

## Yeni kaynak eklemek
Kaynaklar **`sources.yml`** dosyasındadır. En basit yazım yalnızca ana sayfa adresidir (`- ornek-site.com`); ayrıntı istiyorsanız tam tanım yazın.
Site haritası olmayan sitelerde bot ana sayfadaki etkinlik bağlantılarını izler. Hiçbir şey bulunamazsa (ör. etkinlikler sadece JavaScript ile çiziliyorsa) boş döner.
```
python -m rindbot.check --domain ornek-site.com --country TR   # yalnızca adresle deneme (ilk 25 sayfa)
python -m rindbot.check https://site.com/bir-etkinlik-sayfasi --country TR   # sayfadan ne çıkıyor?
python -m rindbot.check --source kaynak-adi                                    # sources.yml'deki kaynağı dene
```
Sonra `sources.yml`'ye bir satır ekleyin: `- {name: site, domain: "https://site.com", country: TR, tz: Europe/Istanbul}`.

## Bilinen sınırlar
- Yalnızca JavaScript ile çizilen ve schema.org işaretlemesi içermeyen siteler (bazı bilet siteleri) boş döner; `STATUS.md` bunu 3 tur sonra uyarır.
- `sources.yml`'deki adresler benim bilgime dayanan adaylardır; gerçek sitelerle ilk çalıştırmada doğrulanır. Üretmeyenleri silin ya da bana bildirin.
- Facebook/Instagram etkinlikleri (giriş gerektirir ve kazımayı yasaklar) kapsam dışıdır.

## Testler (ağ gerekmez)
```
python tests/test_units.py
python tests/test_rind.py      # yerel sahte siteler + git
python tests/test_limits.py    # 100 MB güvencesi, baskı modu, geçmiş sıkıştırma
```
