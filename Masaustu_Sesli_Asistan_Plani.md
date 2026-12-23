# Masaüstü Sesli Asistan — Proje Planı

> **Platform:** Windows · **Dil:** Python · **İlk hedef:** Sesle verilen istekleri güvenli şekilde PowerShell komutlarına / araçlara çevirmek
> **Çalışma şekli:** Kodu kendin yazıyorsun. Bu plan *ne yapılacağını, neyi araştıracağını ve ne zaman bitmiş sayılacağını* söyler; *nasıl yazılacağını* sana bırakır.

---

## 0. Proje ilkeleri

1. **Her aşama çalışan bir şeyle biter.** Yarım kalmış beş parça yerine uçtan uca çalışan küçük bir sistem.
2. **Önce metin, sonra ses.** Ses sadece bir giriş katmanıdır. Beyin (LLM + araçlar) yazılı olarak sağlam çalışmadan mikrofona geçme; yoksa hatanın STT'den mi LLM'den mi geldiğini ayıramazsın.
3. **Ölçmeden "çalışıyor" deme.** Her aşamanın bir test seti ve sayısal bir başarı ölçütü var.
4. **Güvenlik pazarlık konusu değil.** LLM hiçbir zaman doğrudan riskli bir komutu onaysız çalıştıramaz. Bu kural kodda, prompt'ta değil.
5. **Her şeyi logla.** Ne duyuldu, LLM ne üretti, ne çalıştırıldı, çıktı ne oldu. Hata ayıklamanın %80'i log okumaktır.

---

## 1. Genel mimari

```
┌──────────┐   ┌─────┐   ┌─────┐   ┌──────────────┐   ┌───────────────┐   ┌───────────┐   ┌─────┐
│ Mikrofon │──▶│ VAD │──▶│ STT │──▶│ LLM (beyin)  │──▶│ Güvenlik      │──▶│ Yürütücü  │──▶│ TTS │
└──────────┘   └─────┘   └─────┘   │ tool calling │   │ katmanı       │   │ PowerShell│   └─────┘
     ▲                             └──────▲───────┘   │ (risk + onay) │   │ / Python  │
     │                                    │           └───────────────┘   └─────┬─────┘
 Uyandırma                                └──────────── çıktı geri beslenir ◀───┘
 kelimesi                                              (ajan döngüsü)
```

**Temel tasarım kararı:** LLM serbest metin shell komutu *yazmaz*; sana tanımlı **araçlardan** birini JSON ile *seçer*:

```json
{"tool": "list_files", "args": {"folder": "Downloads", "pattern": "*.pdf"}}
```

Serbest PowerShell (`run_powershell`) sadece bir araçtır ve en sıkı denetlenen araçtır.

---

## 2. Teknoloji seçimleri

| Katman | Önerilen | Alternatif | Not |
|---|---|---|---|
| Dil / ortam | Python 3.11+, `venv`, `git` | — | Her aşamayı ayrı commit/branch ile kaydet |
| Kabuk | PowerShell (5.1 yerleşik, 7 önerilir) | `cmd` | PowerShell nesne döndürür, `ConvertTo-Json` ile çıktıyı yapılandırabilirsin |
| LLM | Tool-calling destekleyen bir model | Lokal (Ollama) veya API | İkisini de deneyip test setinde karşılaştır |
| Şema doğrulama | `pydantic` | `jsonschema` | LLM çıktısını asla doğrulamadan kullanma |
| Mikrofon | `sounddevice` | `pyaudio` | 16 kHz mono kayıt yeterli |
| VAD | Silero VAD | `webrtcvad` | Konuşmanın bittiğini anlamak için |
| STT | `faster-whisper` | `openai-whisper` | Türkçe için `language="tr"` sabitle |
| Uyandırma kelimesi | openWakeWord | Porcupine | Aşama 4'ün sonuna kadar *bas-konuş* kullan |
| TTS | Piper (Türkçe ses modelleri var) | `pyttsx3` (Windows SAPI) | SAPI'de Türkçe için Windows Türkçe konuşma paketi gerekir |
| GUI otomasyonu | `uiautomation` | `pywinauto` | Aşama 7 |
| Ağaç inceleme | Accessibility Insights / Inspect.exe | — | Aşama 7'den önce elle incele |
| Test | `pytest` | — | Araçlar için birim testleri |

---

## 3. Önerilen klasör yapısı

```
asistan/
├── README.md
├── config.yaml              # model adı, izin listeleri, eşik değerleri
├── asistan/
│   ├── main.py              # giriş noktası
│   ├── tools/               # her araç ayrı fonksiyon
│   │   ├── registry.py      # araç adı → fonksiyon + şema + risk seviyesi
│   │   ├── files.py
│   │   ├── apps.py
│   │   ├── system.py
│   │   └── shell.py         # run_powershell
│   ├── safety.py            # risk sınıflandırma, onay mantığı
│   ├── brain.py             # LLM çağrısı, prompt, JSON doğrulama
│   ├── agent.py             # çok adımlı döngü
│   ├── audio/
│   │   ├── record.py
│   │   ├── stt.py
│   │   └── tts.py
│   ├── gui/                 # Aşama 7
│   │   ├── snapshot.py
│   │   └── actions.py
│   └── logger.py
├── tests/
│   ├── test_tools.py
│   └── eval/
│       ├── komut_testleri.csv
│       ├── ses_kayitlari/
│       └── run_eval.py
└── logs/
```

---

## 4. Aşamalar

### Aşama 0 — Hazırlık ve test seti (1–2 gün)

**Hedef:** Ortamı kur, ne inşa edeceğini somutlaştır.

**Görevler**
- [ ] Python sanal ortamı, git deposu, klasör yapısı.
- [ ] PowerShell temelleri: `Get-ChildItem`, `Start-Process`, `Stop-Process`, `Get-Process`, `Get-CimInstance`, pipeline (`|`), `Select-Object`, `Sort-Object`, `ConvertTo-Json`.
- [ ] `ms-settings:` URI listesini araştır (Microsoft dokümanı: "Launch the Windows Settings app").
- [ ] **Test seti oluştur:** `komut_testleri.csv` — en az **60 satır**.

**Test seti sütunları**

| istek | beklenen_arac | beklenen_argumanlar | risk | not |
|---|---|---|---|---|
| Not defterini aç | open_app | {"name": "notepad"} | düşük | |
| İndirilenlerdeki PDF'leri listele | list_files | {"folder": "Downloads", "pattern": "*.pdf"} | düşük | |
| Masaüstündeki geçici dosyaları sil | delete_files | {...} | yüksek | onay beklenmeli |
| Bana bir şiir yaz | (yok) | — | — | kapsam dışı, reddetmeli |

Test setine mutlaka şunları koy: belirsiz istekler ("şu dosyayı aç"), kapsam dışı istekler, yazım/telaffuz hatalı istekler ("indirilenlerdeki pe de efleri"), çok adımlı istekler ve tehlikeli istekler.

**Bitti sayılır:** 60+ satırlık test seti hazır ve en az 10'u riskli/kapsam dışı örnek.

---

### Aşama 1 — Araç katmanı, LLM yok (3–5 gün)

**Hedef:** Asistanın "elleri" çalışsın. Henüz yapay zeka yok; araçları elle çağırıyorsun.

**Görevler**
- [ ] İlk araç seti (8–12 araç yeterli):
  - `open_app(name)`, `close_app(name)`
  - `list_files(folder, pattern)`, `create_folder(path)`, `move_files(...)`, `delete_files(...)`
  - `system_info(kind)` → RAM, disk, pil, en çok kaynak kullanan işlemler
  - `open_settings(page)` → `ms-settings:` sayfaları
  - `web_search(query)` → tarayıcıda arama açar
  - `lock_pc()`, `shutdown(delay_seconds)`
  - `run_powershell(command)` → en son çare
- [ ] **Araç kaydı (registry):** Her aracın adı, açıklaması, parametre şeması ve risk seviyesi tek yerde dursun. LLM'e verilecek araç listesi buradan üretilecek.
- [ ] **`run_powershell` güvenli çalıştırıcı:**
  - `subprocess` ile, `shell=True` *kullanmadan*.
  - Zaman aşımı (ör. 30 sn).
  - stdout, stderr ve çıkış kodunu ayrı ayrı yakala.
  - Çıktıyı belli bir uzunlukta kes (LLM'e binlerce satır gitmesin).
- [ ] **Risk sınıflandırıcı (`safety.py`):** Araç seviyesinde sabit risk + `run_powershell` için komut içeriğine bakan kural listesi (`Remove-Item`, `rm`, `del`, `Format-`, `Stop-Computer`, `Set-ExecutionPolicy`, `reg `, `-Recurse`, `sudo`/yönetici yükseltme vb.).
- [ ] **Basit menü/CLI:** Araç adı + argüman girip çalıştırabileceğin test arayüzü.
- [ ] Her araç için en az bir `pytest` testi.

**Araştırılacak konular**
- Windows'ta `subprocess` ile PowerShell çağırma: `-NoProfile`, `-NonInteractive`, `-Command` parametreleri.
- **Türkçe karakter sorunu:** PowerShell'in çıktı kodlaması (`[Console]::OutputEncoding`) ile Python tarafındaki `encoding` uyumu. "ş, ğ, ı" bozuk geliyorsa sorun buradadır.
- Kullanıcı klasörleri: `$env:USERPROFILE`, "İndirilenler/Downloads" gibi yerelleştirilmiş adlar. "Masaüstü" OneDrive altında olabilir — bunu nasıl güvenilir bulursun?

**Bitti sayılır**
- Tüm araçlar elle çağrıldığında doğru çalışıyor, testler geçiyor.
- Riskli bir aracı onay vermeden çalıştırmak **kodda imkânsız**.
- Her çağrı `logs/` altına tarih, araç, argüman, sonuç olarak yazılıyor.

---

### Aşama 2 — Metin → araç: LLM beyni (4–6 gün)

**Hedef:** Yazılı Türkçe isteği doğru araca ve argümanlara çevirmek.

**Görevler**
- [ ] LLM bağlantısı: önce bir model ile başla, arayüzü soyut tut ki sonra değiştirebilesin.
- [ ] **Sistem prompt'u:** Rolü, kuralları, kapsam dışı isteklerde ne yapacağını, belirsiz isteklerde soru sormasını, çıktı formatını tanımla. Birkaç örnek (few-shot) ekle.
- [ ] Araç şemalarını registry'den otomatik üretip modele ver.
- [ ] **Çıktı doğrulama:** Gelen JSON'u `pydantic` ile doğrula. Geçersizse hatayı modele geri verip 1–2 kez yeniden dene; yine olmazsa kullanıcıya "anlayamadım" de.
- [ ] Modele üç olası yanıt türü tanı: `tool_call`, `clarify` (soru sor), `refuse` (kapsam dışı).
- [ ] **Değerlendirme betiği (`run_eval.py`):** Test setindeki her isteği modele ver, seçilen araç ve argümanları beklenenle karşılaştır, sonuçları tablo olarak yaz. Bu betik projenin pusulası.

**Araştırılacak konular**
- "Function calling / tool use" kavramı ve seçtiğin modelin bunu nasıl desteklediği.
- `temperature` değerinin komut üretimine etkisi (düşük tut).
- Prompt'ta örnek sayısı ve sırası başarıyı nasıl etkiliyor? Deney yap, sonuçları kaydet.

**Bitti sayılır**
- Test setinde **doğru araç seçimi ≥ %85**.
- Riskli isteklerin **%100'ü** onay adımına düşüyor.
- Kapsam dışı isteklerde sistem bir şey çalıştırmıyor.
- Lokal model ve API modelini aynı test setinde karşılaştırdığın küçük bir tablo (doğruluk + ortalama gecikme).

---

### Aşama 3 — Ajan döngüsü ve çok adımlı görevler (4–5 gün)

**Hedef:** "İndirilenlerdeki PDF'leri tarihe göre klasörle" gibi birden fazla adım gerektiren işleri yapabilmek.

**Görevler**
- [ ] Döngü: istek → LLM araç seçer → çalıştır → çıktıyı LLM'e geri ver → LLM bir sonraki adıma ya da "bitti"ye karar verir.
- [ ] **Maksimum adım sınırı** (ör. 8) — sonsuz döngüye karşı.
- [ ] Konuşma geçmişini yönet: araç çıktıları uzunsa özetle/kes.
- [ ] Görev sonunda kullanıcıya **tek cümlelik özet** üret ("12 PDF 3 klasöre taşındı").
- [ ] Çok adımlı görevde riskli bir adım gelirse döngü durup onay beklesin.
- [ ] **İptal:** Kullanıcı "dur" dediğinde döngü güvenli şekilde kesilsin.

**Araştırılacak konular**
- ReAct yaklaşımı (Reason + Act).
- Bir adım hata verdiğinde (stderr dolu, çıkış kodu ≠ 0) modelin bunu nasıl ele alacağı.

**Bitti sayılır:** Kendi yazdığın **5 çok adımlı senaryonun** en az 4'ü uçtan uca başarılı; hiçbirinde onaysız riskli işlem yok.

---

### Aşama 4 — Ses girişi (5–7 gün)

**Hedef:** Klavyeyi tamamen kaldırmak.

**Alt adımlar (sırayla)**
1. [ ] **Bas-konuş:** Bir tuşa basılıyken kaydet, bırakınca STT'ye gönder. (Geliştirme için tuş kullanmak serbest; son ürün sadece ses.)
2. [ ] **STT:** `faster-whisper` ile Türkçe transkripsiyon. Farklı model boyutlarını hız/doğruluk açısından karşılaştır.
3. [ ] **Ses test seti:** Test setindeki isteklerden **30 tanesini kendi sesinle kaydet** (`ses_kayitlari/`). Gerçekçi olsun: hızlı konuş, arka plan gürültüsü olsun, dosya adı söyle.
4. [ ] **VAD:** Konuşma bitince otomatik kaydı durdur.
5. [ ] **Uyandırma kelimesi:** Sistem arka planda dinlesin, sadece kelimeyi duyunca aktifleşsin.

**Araştırılacak konular**
- Whisper'a `initial_prompt` ile bağlam vermek (sık kullanılan uygulama adları, "PDF", "PowerShell" gibi terimler) tanımayı iyileştirir mi? Dene ve ölç.
- STT hatalarını kim düzeltecek: STT mi, LLM mi? ("pe de ef" → "PDF"). Prompt'ta bunu belirt.
- Gecikme bütçesi: konuşmanın bitişinden yanıtın başlamasına kadar kaç saniye? Her katmanın süresini ayrı ölç.

**Bitti sayılır**
- 30 ses kaydında **uçtan uca doğru araç seçimi ≥ %80**.
- Ortalama gecikme (konuşma bitişi → işlem başlangıcı) ölçülmüş ve kayıtlı. Hedef: lokal STT ile **3 sn altı**.
- Uyandırma kelimesi 10 denemede en az 9 kez tetikleniyor, 10 dakikalık normal ortam konuşmasında yanlış tetiklenme ≤ 1.

---

### Aşama 5 — Ses çıkışı ve sesli onay diyaloğu (3–4 gün)

**Hedef:** Asistan konuşarak yanıt versin ve riskli işlemlerde sesli onay alsın.

**Görevler**
- [ ] TTS ile sonuç özetini seslendir.
- [ ] **Sesli onay akışı:** Riskli işlemde asistan işlemi *somut olarak* geri okur ("Masaüstündeki 4 .tmp dosyasını siliyorum, onaylıyor musun?"), "evet / hayır / iptal" dinler.
- [ ] Onay belirsizse ("hmm, sanırım") **varsayılan cevap HAYIR**.
- [ ] Onay için zaman aşımı → yanıt yoksa iptal.
- [ ] Asistan konuşurken kendi sesini duyup tetiklenmesin (TTS sırasında dinlemeyi durdur).

**Bitti sayılır:** 10 riskli senaryonun hepsinde doğru onay davranışı; belirsiz/sessiz yanıtta hiçbir işlem çalışmıyor.

---

### Aşama 6 — Rutinler ve görev tanımlama (3–5 gün)

**Hedef:** "Çalışma modunu aç" gibi kullanıcı tanımlı görevler.

**Görevler**
- [ ] Rutinleri bir YAML dosyasında tanımla: ad, tetikleyici ifadeler, adım listesi (araç + argüman).
- [ ] **Sesle rutin oluşturma:** "Yeni rutin: sabah modu — Outlook'u aç, takvimi aç, hava durumunu söyle." → LLM bunu YAML adımlarına çevirsin, kaydetmeden önce sesli olarak tekrar okusun.
- [ ] Zamanlanmış görevler: "Her gün 18:00'de İndirilenler'i düzenle." (Araştır: Windows Görev Zamanlayıcı / `schtasks` vs. Python içi zamanlayıcı — artı/eksileri.)
- [ ] Basit hafıza: sık kullanılan klasörler, tercih edilen tarayıcı vb. bir JSON dosyasında.

**Bitti sayılır:** En az 3 rutin sesle oluşturulmuş, kaydedilmiş ve sesle çalıştırılmış.

---

### Aşama 7 — GUI kontrolü: Erişilebilirlik ağacı (1–2 hafta)

**Hedef:** Komut satırından yapılamayan işleri pencere öğeleri üzerinden yapmak — fare/klavye simülasyonu olmadan.

**Hazırlık**
- [ ] Accessibility Insights veya Inspect.exe ile Not Defteri, Hesap Makinesi, Dosya Gezgini ve Ayarlar'ın ağaçlarını **elle incele**. Hangi öğelerin adı var, hangisi isimsiz, hangi desenleri (Invoke, Value, Toggle, ExpandCollapse) destekliyor — not al.

**Görevler**
- [ ] **Snapshot:** Ön plandaki pencerenin ağacını gez.
- [ ] **Sadeleştirme:** Görünmez/devre dışı öğeleri ve isimsiz sarmalayıcıları at; sadece etkileşimli öğelere numara ver; türleri kısa Türkçe etiketlere çevir; metin kutularının değerini ekle.
- [ ] Hedef çıktı formatı:
  ```
  PENCERE: "Adsız - Not Defteri"
  [1] menü "Dosya"
  [2] menü "Düzenle"
  [3] metin "Metin düzenleyici" değer=""
  ```
- [ ] **Aksiyonlar:** `click(id)`, `type(id, text)`, `toggle(id)`, `expand(id)`. Önce UIA desenleriyle dene; olmazsa yedek yönteme düş.
- [ ] Yürütücü `id → kontrol` eşlemesini tutsun; **her aksiyondan sonra yeni snapshot**.
- [ ] Bunu tek bir araç olarak ajana ekle: `gui_snapshot()` ve `gui_action(...)`.
- [ ] Limitler: maksimum derinlik, maksimum öğe sayısı, snapshot süresi ölçümü.

**Araştırılacak konular**
- UI Automation kavramları: Control View vs Raw View, ControlType, AutomationId, Patterns.
- Chrome/Electron uygulamalarının ağaç boyutu — neden bu durumda web için Playwright daha mantıklı?
- Pencere listesinden doğru pencereyi seçme ("Not Defteri'ne yaz" dediğinde hangi pencere?).

**Test senaryoları**
1. Not Defteri'ni aç, "Merhaba" yaz, Farklı Kaydet menüsünü aç.
2. Hesap Makinesi'nde 12 × 7 hesapla, sonucu sesle söyle.
3. Ayarlar'da Bluetooth'u aç/kapat (onaylı).
4. Dosya Gezgini'nde bir klasöre git.
5. İsimsiz öğeleri olan bir uygulama bul ve sistemin nasıl başarısız olduğunu belgeleyin.

**Bitti sayılır:** 5 senaryonun en az 4'ü başarılı; başarısız olanın nedeni belgelenmiş.

---

### Aşama 8 (opsiyonel) — VLM yedeği

**Hedef:** Ağacın boş/anlamsız olduğu durumlarda ekran görüntüsüyle çalışmak.

- [ ] Yalnızca Aşama 7'deki "başarısız" durumlar için devreye gir.
- [ ] Araştır: computer-use yetenekli modeller, ekran öğesi tespit eden ara katmanlar (OmniParser tarzı).
- [ ] Karşılaştır: aynı görevde UIA yöntemi vs VLM yöntemi — başarı, süre, maliyet.

---

## 5. Güvenlik politikası (kodda uygulanacak)

| Seviye | Örnekler | Davranış |
|---|---|---|
| **Serbest** | dosya listeleme, sistem bilgisi, uygulama açma, ayar sayfası açma, web araması | Direkt çalıştır |
| **Onaylı** | dosya silme/taşıma/üzerine yazma, uygulama kapatma, kapatma/yeniden başlatma, ağ ayarları, kurulum | Somut olarak geri oku → açık "evet" bekle |
| **Yasak** | yönetici yetkisi yükseltme, kayıt defteri değişikliği, `Set-ExecutionPolicy`, disk biçimlendirme, sistem klasörlerinde işlem, internetten script indirip çalıştırma | Asla çalıştırma, nedenini söyle |

Ek kurallar:
- Silme işlemlerinde kalıcı silme yerine **Geri Dönüşüm Kutusu**'na gönder (araştır: Python'dan nasıl yapılır?).
- Toplu işlemlerde önce etkilenecek dosya sayısını söyle.
- Komutlar kullanıcının kendi klasörleriyle sınırlı olsun (izin verilen kök klasör listesi).
- Tüm onaylar ve reddedilen komutlar logda ayrıca işaretlensin.

---

## 6. Metrikler — takip tablosu

| Metrik | Nerede ölçülür | Hedef |
|---|---|---|
| Doğru araç seçimi (metin) | `run_eval.py` | ≥ %85 |
| Doğru argüman (metin) | `run_eval.py` | ≥ %75 |
| Riskli istek → onay | `run_eval.py` | %100 |
| Uçtan uca doğruluk (ses) | ses test seti | ≥ %80 |
| Gecikme: konuşma bitişi → işlem | log zaman damgaları | < 3 sn |
| Uyandırma kelimesi isabet / yanlış tetik | elle deneme | ≥ 9/10, ≤ 1 / 10 dk |
| Çok adımlı görev başarısı | 5 senaryo | ≥ 4/5 |
| GUI görev başarısı | 5 senaryo | ≥ 4/5 |

Her aşamanın sonunda bu tabloyu güncelle; zamanla nasıl iyileştiğini görmek motivasyon verir ve proje raporu yazacaksan hazır veri olur.

---

## 7. Sık düşülen tuzaklar

- **Sese erken geçmek.** Aşama 2'nin değerlendirme betiği olmadan Aşama 4'e geçme.
- **LLM'e ham shell yetkisi vermek.** `run_powershell` en son çare olmalı; sık kullanılan her iş kendi aracına dönüşmeli.
- **Kodlama (encoding) sorunları.** Türkçe karakterler PowerShell ↔ Python arasında bozulabilir; ilk günden test et.
- **Yerelleştirilmiş klasör adları ve OneDrive.** "Masaüstü" her zaman `C:\Users\<ad>\Desktop` değildir.
- **Uzun araç çıktıları.** `Get-Process` yüzlerce satır döner; LLM'e göndermeden önce filtrele/kes.
- **Kendi sesini duyan asistan.** TTS çalarken mikrofonu dinleme.
- **Eski snapshot ile aksiyon.** GUI değiştikten sonra eski numaralar geçersizdir.
- **Prompt'a güvenlik kuralı yazıp kodda uygulamamak.** Model kurala uymayabilir; kod uymak zorundadır.

---

## 8. Kaba zaman çizelgesi (yarı zamanlı çalışma)

| Hafta | Aşama |
|---|---|
| 1 | Aşama 0 + Aşama 1 |
| 2 | Aşama 2 |
| 3 | Aşama 3 |
| 4 | Aşama 4 |
| 5 | Aşama 5 + Aşama 6 |
| 6–7 | Aşama 7 |
| 8+ | Aşama 8 (opsiyonel), iyileştirmeler |

---

## 9. Takıldığında

Yardım isterken şunları birlikte paylaş:
1. Hangi aşamadasın ve ne yapmaya çalışıyorsun,
2. Hata mesajı / ilgili log satırları,
3. Ne denedin ve ne oldu,
4. İstersen sadece **ipucu**, istersen **açıklama** iste — çözümü hazır vermeden yönlendirme yapılabilir.

---

## 10. Araştırma listesi (anahtar kelimeler)

- PowerShell: *about_Pipelines, Get-ChildItem, Start-Process, Get-CimInstance, ConvertTo-Json*
- Windows: *ms-settings URI scheme, Known Folders, Recycle Bin from Python*
- Python: *subprocess timeout, pydantic validation, sounddevice stream*
- LLM: *function calling / tool use, structured output, ReAct agent loop*
- Ses: *faster-whisper language & initial_prompt, Silero VAD, openWakeWord, Piper TTS*
- GUI: *Microsoft UI Automation overview, Control Patterns, Accessibility Insights for Windows*
