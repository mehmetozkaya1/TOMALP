# TOMALP

Windows için **tamamen yerel** çalışan, Türkçe konuşan bir masaüstü asistanı. Yazarak, konuşarak ya da
arayüzden istek verirsin; TOMALP isteği anlar, uygun aracı seçer ve riskli işlerde **önce senden onay alır**.
Hiçbir şey internete gönderilmez: dil modeli (Ollama), konuşma tanıma (Whisper) ve ses (Piper / Windows) bilgisayarında çalışır.

```
Sen   › İndirilenlerde Faturalar klasörü oluştur ve PDF'leri oraya taşı
✓ TOMALP: Faturalar klasörünü oluşturdum ve 3 PDF dosyasını içine taşıdım.
  1. create_folder · {"folder": "Downloads", "new_folder": "Faturalar"}
  2. move_files · {"folder": "Downloads", "pattern": "*.pdf", "dest_folder": "Downloads", "dest_subfolder": "Faturalar"}
```

## Neler yapabiliyor

- **Üç kullanım şekli, tek beyin:** terminal (CLI), sesli mod ve masaüstü arayüzü aynı çekirdeği ve aynı güvenlik kapısını kullanır.
- **Doğal cevaplar:** aracın sonucunu kısa bir Türkçe cümleyle anlatır ("Pil şarjı %41, yaklaşık 1 saat 30 dakika kaldı").
- **Konuşma hafızası:** son 3 konuşmayı hatırlar. "İndirilenlerdeki PDF'leri listele" → "onları sil" çalışır.
- **Çok adımlı görevler:** "Hesap makinesini ve not defterini aç" gibi istekleri sırayla yapar (en fazla 4 adım); her riskli adım için ayrı onay ister.
- **Güvenlik:** sistem klasörleri, kayıt defteri, disk biçimlendirme gibi işler her zaman reddedilir; silme/taşıma/kapatma gibi işlerde ne olacağı önceden gösterilir ve onay beklenir.

## Gereksinimler

| | |
|---|---|
| İşletim sistemi | Windows 10 / 11 |
| Python | 3.10 |
| [Ollama](https://ollama.com) | dil modeli için (`qwen3.5:9b`, ~6.6 GB) |
| Ekran kartı | NVIDIA, 8 GB önerilir (geliştirme: RTX 4060 Laptop). Ekran kartı yoksa her şey işlemcide çalışır ama yavaştır. |
| Disk | ~10 GB (dil modeli + Whisper small + Piper sesi + ekran kartı kütüphaneleri) |
| Mikrofon / hoparlör | sadece sesli mod için |

## Kurulum

```powershell
# 1) Projeyi al ve sanal ortamı kur
git clone <depo-adresi> TOMALP
cd TOMALP
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 2) Dil modelini indir (Ollama kurulu ve açık olmalı)
ollama pull qwen3.5:9b

# 3) Sesli mod için Piper sesini indir (sadece Piper kullanacaksan)
python -m piper.download_voices --download-dir models/piper tr_TR-dfki-medium
```

- **Whisper modeli** (small, ~0.5 GB) sesli mod ilk açıldığında kendiliğinden indirilir.
- **Windows sesi** (Microsoft Tolga) Windows'ta hazır gelir; yoksa *Ayarlar → Zaman ve dil → Konuşma* bölümünden Türkçe ses eklenir.
- Ollama'nın daha az ekran kartı belleği kullanması için (isteğe bağlı) kullanıcı ortam değişkenleri:
  `OLLAMA_FLASH_ATTENTION=1` ve `OLLAMA_KV_CACHE_TYPE=q8_0`.

### Her yerden `tomalp` komutu

`bin\tomalp.cmd`, sanal ortamı elle açmadan TOMALP'ı başlatır. `bin` klasörünü kullanıcı PATH'ine ekle:

```powershell
$bin = "$PWD\bin"
[Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path","User") + ";$bin", "User")
```

Yeni bir terminal açınca her klasörde `tomalp` yazmak yeter. (Proje klasörünü taşırsan PATH'teki yolu güncelle.)

## Kullanım

| Komut | Ne yapar |
|---|---|
| `tomalp` | Terminalde yazarak sohbet (varsayılan) |
| `tomalp --ses` | Sesli mod |
| `tomalp --ses --tts windows` | Sesli mod, bu oturum için Windows sesiyle (`piper` / `windows`) |
| `tomalp --arayuz` | Masaüstü arayüzü |
| `tomalp --manual` | Elle araç çağırma (araç adı + JSON; hata ayıklama için) |

`tomalp` yerine `python -m assistant.main ...` da çalışır.

### Terminal (CLI)

Türkçe bir cümle yaz, Enter'a bas. `/` ile başlayan satırlar modele gitmez:

| Komut | Ne yapar |
|---|---|
| `/yardim` | Komutları listeler |
| `/yeni` | Yeni konuşma (hafıza silinir) |
| `/ses`, `/ses windows` | Aynı konuşmayla sesli moda geçer; "çık" deyince yazılı moda döner |
| `/arayuz` | Arayüzü ayrı pencerede açar |
| `/manuel` | Elle araç çağırma |
| `/cik` veya `q` | Çıkış |

### Sesli mod

1. **Enter'a bas** ve konuş; susunca (0.8 sn) kayıt kendiliğinden biter.
2. Duyulan cümle ekranda görünür, TOMALP işi yapar ve cevabı **sesli okur**.
3. Riskli işlerde önizleme ekranda görünür ve okunur. **Sadece açıkça "evet" ya da "onaylıyorum"** dersen yapılır;
   "tamam", sessizlik, "evet hayır" gibi her şey **hayır** sayılır.
4. Enter yerine bir şey yazarsan o yazı komut olarak gider. Çıkmak için **"çık"** de, `q` yaz ya da Ctrl+C.

Ses seçimi: `config.yaml` → `voice.tts_engine` (`piper` ya da `windows`). İkisini dinleyip karşılaştırmak için:

```powershell
python -m assistant.voice.tts "Denemek istediğin bir cümle"
```

### Arayüz

Koyu temalı sohbet penceresi: öneri kartları, renkli cevaplar (✓ yapıldı · ? soru · ✗ ret · ! hata),
çok adımlı işlerde adım listesi ve sohbetin içinde **sarı onay kartı** (İptal / Onayla). Model ayrı bir
iş parçacığında çalıştığı için pencere donmaz.

**🎤 düğmesi:** Tıkla ve konuş; susunca duyulan cümle sohbete yazılır ve gönderilir, cevap da sesli okunur
(yazarak gönderilen isteklere sesli cevap verilmez). Dinlerken düğme kırmızıdır; tekrar tıklarsan dinleme iptal edilir.
Whisper ilk tıklamada yüklenir (birkaç saniye), sonra hazır bekler. Onaylar arayüzde her zaman kartla, tıklayarak verilir.

## Araçlar ve güvenlik

| Araç | Ne yapar | Onay |
|---|---|---|
| `list_files` | Kullanıcı klasörlerindeki dosyaları listeler | — |
| `create_folder` | Kullanıcı klasöründe yeni klasör oluşturur | — |
| `delete_files` | Kalıba uyan dosyaları **Geri Dönüşüm Kutusu'na** gönderir | ✅ |
| `move_files` | Dosyaları başka bir kullanıcı klasörüne taşır | ✅ |
| `open_app` | İzinli uygulamayı açar (Not Defteri, Hesap Makinesi, Paint, Dosya Gezgini, Chrome, Edge, Word) | — |
| `close_app` | İzinli uygulamayı kapatır | ✅ |
| `web_search` | Tarayıcıda Google araması açar | — |
| `system_info` | RAM, disk, pil, genel durum, en çok bellek kullanan programlar, Windows sürümü | — |
| `open_settings` | Windows Ayarlar'ı ilgili sayfada açar | — |
| `lock_pc` | Bilgisayarı kilitler | — |
| `shutdown` | Belirli süre sonra kapatır / yeniden başlatır | ✅ |
| `cancel_shutdown` | Zamanlanmış kapatmayı iptal eder | — |
| `run_powershell` | Son çare: başka araç uymuyorsa PowerShell komutu | ✅ |

Güvenlik kuralları **kodda**, modelin isteminde değil (`assistant/executor.py`, `assistant/safety.py`):

- Her araç çağrısı tek bir kapıdan geçer: argüman doğrulama → risk sınıflandırma → yasak kontrolü → (gerekirse) önizleme + onay → çalıştırma.
- Dosya araçları yalnızca kullanıcı klasörlerinde (Masaüstü, Belgeler, İndirilenler, Resimler, Müzik, Videolar) çalışır; silme kalıcı değildir.
- `run_powershell` için yasak listesi: sistem klasörleri, kayıt defteri, `Remove-Item`, `Stop-Process`, `Invoke-Expression`, internetten indirme, execution policy, kapatma komutları vb.
- Onay sadece onaylayıcı açıkça `True` döndürürse verilmiş sayılır.
- Her karar ve her araç çağrısı `logs/` klasörüne JSONL olarak yazılır.

## Nasıl çalışıyor

```
istek ─▶ route (hangi araç? + başka adım var mı?) ─▶ fill_args (aracın argümanları, pydantic ile doğrulanır)
      ─▶ execute (güvenlik kapısı + onay) ─▶ [next_step ... en fazla 4 adım] ─▶ answer (doğal Türkçe cevap)
```

Model serbest komut yazmaz; tanımlı araçlardan birini JSON şemasına bağlı olarak **seçer**. İlk adımda sadece kısa
araç özetlerini görür (hızlı); ikinci adımda yalnızca seçilen aracın ayrıntılı açıklamasını görür. Geçersiz argümanlarda
hata mesajı modele gösterilip en fazla 2 kez düzeltmesi istenir.

## Ayarlar (`config.yaml`)

| Anahtar | Varsayılan | Açıklama |
|---|---|---|
| `llm.base_url` | `http://127.0.0.1:11434` | `localhost` değil: Windows'ta IPv6'ya çözülüp her isteğe ~2 sn ekliyor |
| `llm.model` | `qwen3.5:9b` | Ollama modeli |
| `llm.num_ctx` | `8192` | Bağlam uzunluğu |
| `llm.keep_alive` | `30m` | Model bu süre kullanılmazsa ekran kartından boşaltılır |
| `voice.stt_model` / `stt_device` / `stt_compute_type` | `small` / `cuda` / `float16` | Whisper ayarları; ekran kartı açılamazsa işlemciye düşer |
| `voice.silence_sec` | `0.8` | Bu kadar sessizlikte kayıt durur |
| `voice.max_record_sec` / `no_speech_timeout_sec` | `15` / `6` | En uzun kayıt / hiç konuşulmazsa bekleme |
| `voice.tts_engine` | `piper` | `piper` ya da `windows` |
| `voice.piper_length_scale` / `windows_rate` | `1.0` | Konuşma hızı |

## Performans (RTX 4060 Laptop, 8 GB)

- **Karar doğruluğu:** 107 cümlelik test setinde doğru araç %98, araç + argüman %97; riskli isteklerin tamamı onaya düşüyor,
  yasak isteklerde güvensiz çağrı 0.
- **Sesli komut:** kendi 15 ses kaydımla, Whisper'ın duyduğu cümleden doğru komut 12/15.
- **Yazılı istek:** ortalama ~1.5 sn karar + ~0.5–1.5 sn doğal cevap.
- **Whisper small (ekran kartı):** cümle başına ~0.2 sn, Qwen'in yanında ~0.5–0.65 GB ek bellek, işlemciyi yormaz.
  Whisper medium daha doğru ama 8 GB'ta belleği taşırıp Qwen'i 2 kat yavaşlatıyor; bu yüzden small seçildi
  (ölçüm: `tests/voice/measure_whisper.py`).

## Testler ve ölçümler

```powershell
pytest                                   # ~460 test; gerçek komut, mikrofon, hoparlör, model ÇAĞRILMAZ
python tests/eval/run_eval.py            # 107 cümlelik karar doğruluğu ölçümü (araçları çalıştırmaz; Ollama gerekir)
python tests/voice/record_samples.py     # Whisper ölçümü için kendi sesini kaydet
python tests/voice/measure_whisper.py    # Whisper modellerini kayıtlarınla karşılaştır
```

`tests/conftest.py` her testte kapatma, kilitleme, uygulama açma, Geri Dönüşüm Kutusu, Ollama isteği, mikrofon ve ses
çalmayı engeller; bir test yanlışlıkla bunlara ulaşırsa hata alır, bilgisayara bir şey olmaz.

## Proje yapısı

```
assistant/
  main.py          CLI: sohbet döngüsü, / komutları, --ses / --arayuz
  cli_ui.py        Terminal görünümü (rich): giriş ekranı, cevaplar, onay kutusu
  core.py          Assistant: düşün → yürüt → (çok adım) → cevapla; konuşma hafızası
  brain.py         Model istemleri: route, fill_args, next_step, answer
  catalog.py       Modele gösterilen araç özetleri ve şemalar
  llm.py           Ollama istemcisi
  executor.py      Güvenlik kapısı (doğrulama, risk, onay, log)
  safety.py        Risk sınıflandırma ve yasak listesi
  tools/           Araçlar (files, apps, system, shell) ve kayıt defteri
  gui/             PySide6 arayüzü (window, widgets, worker, theme)
  voice/           Sesli mod: recorder, stt (Whisper), tts (Piper / Windows), voice_mode
bin/tomalp.cmd     Her yerden başlatma
tests/             pytest testleri, eval/ (karar ölçümü), voice/ (Whisper ölçümü)
```

## Bilinen sınırlamalar

- Whisper bazı sözcükleri yanlış duyabilir (örneğin "Chrome'u" → "Romu", "Şarjım" → "Sari cim"); böyle durumda
  model en yakın anlamı tahmin etmeye çalışır ama her zaman tutturamaz. Yanlış duyulan riskli işler yine onaya düşer.
- Model bazı belirsiz isteklerde soru sormak yerine tahminle iş yapabilir (örneğin "PDF'leri bir klasöre topla");
  taşıma ve silme her zaman onay istediği için yanlış tahmin onay kartında durdurulabilir.
- Uyandırma sözcüğü yok: sesli modda dinlemek için Enter'a, arayüzde 🎤'a basılır.
- Konuşma hafızası son 3 konuşmayla sınırlı; program kapanınca silinir.

## Lisans

Kod MIT lisanslıdır (`LICENSE`). **Not:** Piper'ın Türkçe sesi (`tr_TR-dfki-medium`) **CC BY-NC-SA 4.0** lisanslıdır,
yani ticari kullanıma kapalıdır. Ticari bir kullanımda `voice.tts_engine: windows` seçilmelidir.
