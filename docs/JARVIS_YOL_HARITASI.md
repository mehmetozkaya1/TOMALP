# TOMALP → Jarvis yol haritası

Tarih: 27 Aralık 2026. Amaç: TOMALP'ı çağırınca açılan bir programdan, hep hazır bekleyen, akıcı konuşan ve
gerektiğinde kendiliğinden haber veren bir asistana dönüştürmek.

Kararlar: Kadın sesi yok. Uyandırma sözcüğü yok (dinlemek için tuş / 🎤 / kısayol).

## 1. Hep açık olması — sıradaki iş
- [ ] Sistem tepsisinde çalışma; Windows açılınca başlama (isteğe bağlı).
- [ ] Genel kısayol (örneğin Ctrl+Space): hangi programdayken olursa olsun küçük pencere açılır ve dinlemeye başlar.
- [ ] Yeni arayüz: sese tepki veren canlı küre/halka (dinlerken sesle titreşir, düşünürken döner, konuşurken dalgalanır),
      kenarlıksız yarı saydam pencere, canlı CPU / RAM / ekran kartı / pil göstergeleri, akarak gelen yazılar.
      Filmdeki arayüzün kopyası değil, TOMALP'a özgü bir tasarım. Kayıtçıdaki `on_level` altyapısı hazır.

## 2. Daha fazla işlem (araçlar) — 27 Aralık gecesi eklendi
- [x] Medya ve ses: ses seviyesi, sessiz, oynat/durdur, sonraki/önceki şarkı (`media_control`).
- [x] Pencere yönetimi: öne getir, küçült, büyüt, sola/sağa yasla, masaüstünü göster (`window_control`).
- [x] Herhangi bir uygulama: Başlat menüsündeki programlar (`open_any_app`).
- [x] Zamanlayıcı ve hatırlatma: Windows Görev Zamanlayıcı ile; TOMALP kapalıyken de bildirim gelir
      (`set_reminder`, `list_reminders`, `cancel_reminder`).
- [x] Gerçek bilgi: hava durumu cevabı (`get_weather`), saat/tarih (`get_datetime`).
- [x] Pano ve ekran: panoyu okuma/yazma (`clipboard`), ekran görüntüsü (`take_screenshot`).
- [x] Dosya bulma ve açma (`find_files`, `open_file`).
- [x] Parlaklık (`set_brightness`), Wi-Fi / Bluetooth aç-kapa (`set_radio`).

Teknik not: Araç sayısı arttıkça 9B'lik modelin doğru aracı seçmesi zorlaşır. Gerekirse iki kademeli seçim
(önce kategori, sonra araç) eklenecek. Mevcut route + fill_args yapısı buna uygun.

## 3. Akıcı konuşma
- [ ] Takip penceresi: cevaptan sonra birkaç saniye dinlemeye devam etme ("peki onu da kapat").
- [ ] Cümle cümle okuma: ilk cümle hazır olur olmaz konuşmaya başlama.
- [ ] Söz kesme: asistan konuşurken araya girilince susma.
- [ ] Kişilik: tutarlı üslup, hafif espri (istem işi).

## 4. Kalıcı hafıza ve kendiliğinden bildirimler
- [ ] Kalıcı hafıza: "benim adım …", "raporları hep Belgeler/İş'e koy" gibi bilgileri saklama.
- [ ] Bildirimler: pil düşük, hatırlatma, sabah özeti (disk doluluğu, hava durumu).

## Sınırlar
- 8 GB ekran kartında Qwen + Whisper belleği neredeyse dolduruyor; ekranı görüp anlayan bir model aynı anda sığmaz.
- Yeni araçlar da aynı güvenlik kapısından geçer; riskli olanlar (ör. Wi-Fi/Bluetooth kapatma) onay ister.
