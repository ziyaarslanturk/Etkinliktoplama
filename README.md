# Etkinlik Toplama Botu

Dünyada ve Türkiye'de **kamp, karavan, doğa sporları (trekking, balıkçılık, tırmanış, kano…)** ve **konser / festival** etkinliklerini
her gün toplar, **tarihi geçenleri siler** ve Trailo uygulamasının **Akış > Rind** menüsünün okuduğu biçimde GitHub Pages'te yayınlar.

Uygulama şu adresleri okur (kodda `RindRepo`):

| Dosya | Adres |
|---|---|
| Tüm ülkeler | `https://ziyaarslanturk.github.io/Etkinliktoplama/events.json` |
| Tek ülke | `https://ziyaarslanturk.github.io/Etkinliktoplama/events/TR.json` |

Rind kategorileri: `camping`, `caravan`, `outdoor_sports`, `music_nature` (bot yalnızca bunları üretir).

## Kurulum (bir kez, ~5 dakika)

1. Bu zipteki **tüm dosyaları** `ziyaarslanturk/Etkinliktoplama` deposunun köküne kopyalayıp `main` dalına commit/push edin.
2. **Settings → Pages**: *Source* = `Deploy from a branch`, *Branch* = `main`, klasör = `/docs`.
3. **Settings → Actions → General → Workflow permissions**: `Read and write permissions` seçin (bot `docs/` klasörüne yazar).
4. **Ticketmaster anahtarı** (ücretsiz): <https://developer.ticketmaster.com> adresinden "API Key" alın →
   **Settings → Secrets and variables → Actions → New repository secret**, ad: `TICKETMASTER_API_KEY`.
5. **Actions → "Etkinlik topla" → Run workflow** ile ilk çalıştırmayı yapın. Sonrasında her gün 03:17 UTC'de kendisi çalışır.

> Anahtar olmadan da bot çalışır ama yalnızca elle ve kendi eklediğiniz kaynaklardan (aşağıda) etkinlik toplar.

## Etkinlik kaynakları (`config/sources.yml`)

| Kaynak | Ne sağlar | Not |
|---|---|---|
| **Ticketmaster** | Konser / festival / açık hava, 22 ülke (TR dahil) | Anahtar gerekir. Ülke ve anahtar kelimeleri ayardan değiştirin. |
| **JSON-LD sayfaları** | Fuar siteleri, dernekler, bilet siteleri (schema.org `Event`) | `jsonld_pages` listesine sayfa adresi ekleyin. `robots.txt`'e uyulur. |
| **WordPress listeleri** (`wp_listings`) | Haber/etkinlik sayfası olan dernek siteleri. **UKKF (`ukkf.org/etkinlikler`) hazır ekli** | Listedeki tarih yayın tarihidir; bot her yazıyı açıp içindeki `Tarih:` satırından etkinlik tarihini çıkarır. |
| **iCal (.ics)** | Dernek / kulüp / fuar takvimleri (tekrarlayanlar açılır) | `ics_feeds` listesine takvim adresi ekleyin. |
| **Elle liste** | Kaynağı olmayan fuar ve buluşmalar | `data/manual_events.yml` |

**Önemli:** Türkiye'deki karavan/kamp/balıkçılık fuarları ve doğa topluluklarının çoğu için hazır bir API yoktur. Bu alanda
verinin asıl kalitesi, `jsonld_pages` / `ics_feeds` / `manual_events.yml` içine **sizin ekleyeceğiniz güvenilir kaynaklara** bağlıdır.
Varsayılan olarak bu listeler boştur (uydurma adres koymadım).

## UKKF (ukkf.org) kazıyıcısı

`ukkf.org/etkinlikler/` bir WordPress haber listesidir; etkinlik tarihi listede değil yazının içindedir. Bot:

1. Listedeki yazı adreslerini (`/YYYY/AA/GG/yazi/`) bulur (CSS sınıfına bağlı değildir, tema değişse de çalışır), son 240 günün en yeni 40 yazısını açar.
2. Başlık, `Tarih:` / `Konum:` / `Konaklama:` / `Katılım Ücreti:` satırları ve afiş görselini okur; sitenin üst menü ve alt bilgisini (adres, telefon) hariç tutar.
3. Etkinlik tarihini Türkçe metinden çıkarır: `3-11 Ekim 2026`, `18 – 19 – 20 Eylül`, `25 Haziran-5 Temmuz 2026`, `(22-26 TEMMUZ)`. Yıl yazılmamışsa yazının yayın tarihine göre belirler; yayın tarihini etkinlik tarihi sanmaz.
4. Tarihi bulunamayan, geçmiş, "genel kurul / toplantı ilanı / kareler" gibi duyuru ve haber yazılarını almaz. Başlığı BÜYÜK HARFLİ ise okunur hale getirir.
5. `robots.txt`'e uyar, istekler arasında bekler (günde ~41 istek).

Aynı yapıdaki başka bir dernek sitesi için `wp_listings` altına yeni bir blok eklemeniz yeter.

## Nasıl çalışır

1. Kaynaklar okunur → başlığa göre kategori verilir (`collector/classify.py`; Türkçe/İngilizce/Almanca anahtar kelimeler).
   Hiçbir kategoriye uymayan etkinlik (ör. genel bir tarım fuarı) **alınmaz**. Varsayılan olarak yalnızca başlık taranır; bir kaynak için
   `use_text: true` yazarsanız açıklama da taranır.
2. Aynı etkinlik (başlık + gün + ülke) birden çok kaynakta varsa tek kayıt tutulur (öncelik: elle > JSON-LD > iCal > Ticketmaster).
3. Önceki `docs/events.json` ile birleştirilir:
   * **Bitiş günü bugünden önce olan etkinlik silinir** (`grace_days` ile bir gün tolerans verilebilir).
   * Kaynağı bu çalışmada başarıyla okunmuş ama listede artık görünmeyen (iptal/kaldırılmış) etkinlik `stale_days` (21) gün sonra silinir.
   * Bir kaynak geçici olarak hata verirse onun eski kayıtları **korunur** (liste boşalmaz).
4. `docs/events.json` ve `docs/events/<ÜLKE>.json` yazılır; etkinliği kalmayan ülkenin dosyası silinir (uygulama 404'ü "etkinlik yok" sayar).
5. Değişiklik varsa bot `docs/` klasörünü depoya commit eder → GitHub Pages yayınlar.

Saatler kaynakta yazıldığı gibi **yerel (duvar) saati** olarak saklanır; uygulama da böyle gösterir. UTC ("Z") damgalı saatlerde yerel karşılığı
bilinemediği için saat gösterilmez, yalnızca tarih gösterilir.

## Elle etkinlik ekleme

`data/manual_events.yml` dosyasına ekleyin (örnek dosyanın başında yorum olarak var):

```yaml
- title: "Örnek Karavan Fuarı"
  start_date: "2027-05-14"
  end_date: "2027-05-17"
  city: "İstanbul"
  country: "TR"
  url: "https://ornek.com"
  interest: caravan
```

## Yerelde deneme

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v          # testler
TICKETMASTER_API_KEY=xxxx python -m collector.main --dry-run   # yazmadan dene
python -m collector.main                           # docs/ klasörünü günceller
```

## Sorun giderme

* **Actions kırmızı oldu**: tüm denenen kaynaklar hata verdi demektir (anahtar yanlış / ağ). Log'da `HATA:` satırlarına bakın.
  Bu durumda bile `docs/` temizlenmiş olarak yazılır, eski etkinlikler korunur.
* **Uygulamada Rind boş**: Pages açık mı (`.../events.json` tarayıcıda açılıyor mu), ilk çalıştırma yapıldı mı, kaynak ekli mi kontrol edin.
* **Push reddedildi**: Workflow permissions "Read and write" olmalı (Kurulum 3).
