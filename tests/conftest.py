"""Bütün testlerin ortak hazırlıkları.

ÖNEMLİ: `guard` fikstürü her testte otomatik çalışır ve gerçek sistem çağrılarını
(kapatma, taskkill, kilitleme, uygulama/tarayıcı açma, Geri Dönüşüm Kutusu) engeller.
Bir test bunlardan birine yanlışlıkla ulaşırsa RuntimeError alır; bilgisayara hiçbir şey olmaz.
Bir test sahte bir davranış istiyorsa aşağıdaki fikstürleri (fake_run, startfile, ...) kullanır.
"""
import json
import os
import subprocess
import webbrowser
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from assistant import logger
from assistant.tools import desktop, files, hardware, launcher, media, reminders, system, window
from assistant.voice import recorder, stt, tts


def _blocked(what):
    def fail(*args, **kwargs):
        raise RuntimeError(f"GÜVENLİK: Testte gerçek {what} çağrısı yapıldı! Sahte fonksiyon kullan.")
    return fail


class BlockedApi:
    """Her metodu hata veren sahte işletim sistemi arayüzü (media.api, window.api ... yerine)."""

    def __init__(self, what):
        self._what = what

    def __getattr__(self, name):
        return _blocked(f"{self._what}.{name}")


@pytest.fixture(autouse=True)
def guard(monkeypatch, tmp_path):
    # Loglar gerçek logs/ klasörünü kirletmesin, testin geçici klasörüne yazılsın.
    monkeypatch.setattr(logger, "LOGS_PATH", tmp_path / "logs")
    # Gerçek komutlar (shutdown, taskkill, powershell) asla çalışmasın.
    monkeypatch.setattr(subprocess, "run", _blocked("subprocess.run"))
    # Uygulama / Ayarlar / tarayıcı açılmasın.
    monkeypatch.setattr(os, "startfile", _blocked("os.startfile"))
    monkeypatch.setattr(webbrowser, "open", _blocked("webbrowser.open"))
    # Ekran kilitlenmesin.
    fake_user32 = SimpleNamespace(LockWorkStation=_blocked("LockWorkStation"))
    monkeypatch.setattr(system, "ctypes", SimpleNamespace(windll=SimpleNamespace(user32=fake_user32)))
    # Geri Dönüşüm Kutusu'na bir şey gitmesin.
    monkeypatch.setattr(files, "send2trash", _blocked("send2trash"))
    # Testler gerçek modele (Ollama) istek göndermesin; hem yavaş hem ekran kartını meşgul eder.
    monkeypatch.setattr(requests, "post", _blocked("requests.post"))
    # Mikrofon açılmasın, Whisper modeli yüklenmesin (ekran kartı + birkaç saniye).
    monkeypatch.setattr(recorder, "_open_stream", _blocked("mikrofon (sounddevice.InputStream)"))
    monkeypatch.setattr(stt, "_load_whisper", _blocked("Whisper modeli yükleme"))
    # Hoparlörden ses çıkmasın, ses modelleri yüklenmesin.
    monkeypatch.setattr(tts, "_play", _blocked("ses çalma (sounddevice.play)"))
    monkeypatch.setattr(tts, "_load_piper", _blocked("Piper modeli yükleme"))
    monkeypatch.setattr(tts, "_windows_synthesize_wav", _blocked("Windows sesi"))
    # Yeni araçların işletim sistemi çağrıları: ses seviyesi, medya tuşları, pencereler, pano,
    # ekran görüntüsü, parlaklık, Wi-Fi/Bluetooth asla gerçekten değişmesin.
    monkeypatch.setattr(media, "api", BlockedApi("media.api (ses/medya tuşu)"))
    monkeypatch.setattr(window, "api", BlockedApi("window.api (pencere)"))
    monkeypatch.setattr(desktop, "api", BlockedApi("desktop.api (pano/ekran görüntüsü)"))
    monkeypatch.setattr(hardware, "api", BlockedApi("hardware.api (parlaklık/Wi-Fi/Bluetooth)"))
    # İnternete istek gitmesin (hava durumu).
    monkeypatch.setattr(requests, "get", _blocked("requests.get"))
    # Hatırlatmalar gerçek data/ klasörüne yazılmasın; uygulama listesi önbelleği testler arasında taşınmasın.
    monkeypatch.setattr(reminders, "STORE_PATH", tmp_path / "data" / "reminders.json")
    monkeypatch.setattr(launcher, "_cache", {"time": 0.0, "apps": []})


# ---------- Yardımcı sınıflar ----------

class Approver:
    """Sahte onaylayıcı: hep aynı cevabı verir ve kendisine ne sorulduğunu kaydeder."""

    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def __call__(self, tool_name, args, reason):
        self.calls.append((tool_name, args, reason))
        return self.answer

    @property
    def asked(self):
        return len(self.calls) > 0

    @property
    def last_reason(self):
        return self.calls[-1][2]


class FakeRun:
    """Sahte subprocess.run: komutu çalıştırmaz, sadece kaydeder ve istenen sonucu döndürür."""

    def __init__(self):
        self.calls = []
        self.returncode = 0
        self.stdout = ""
        self.stderr = ""
        self.raises = None

    def __call__(self, args, **kwargs):
        self.calls.append((list(args), kwargs))
        if self.raises is not None:
            raise self.raises
        return SimpleNamespace(returncode=self.returncode, stdout=self.stdout, stderr=self.stderr)

    @property
    def commands(self):
        return [args for args, _ in self.calls]


class Recorder:
    """Basit sahte fonksiyon: çağrıları kaydeder, `result` değerini döndürür."""

    def __init__(self, result=None):
        self.calls = []
        self.result = result

    def __call__(self, *args, **kwargs):
        self.calls.append(args)
        return self.result


# ---------- Fikstürler ----------

@pytest.fixture
def yes():
    return Approver(True)


@pytest.fixture
def no():
    return Approver(False)


@pytest.fixture
def fake_run(monkeypatch):
    fake = FakeRun()
    monkeypatch.setattr(subprocess, "run", fake)
    return fake


@pytest.fixture
def startfile(monkeypatch):
    fake = Recorder()
    monkeypatch.setattr(os, "startfile", fake)
    return fake


@pytest.fixture
def browser(monkeypatch):
    fake = Recorder(result=True)
    monkeypatch.setattr(webbrowser, "open", fake)
    return fake


@pytest.fixture
def lock(monkeypatch):
    """Sahte LockWorkStation. Varsayılan dönüş 1 (başarılı); test `lock.result = 0` yapabilir."""
    fake = Recorder(result=1)
    fake_user32 = SimpleNamespace(LockWorkStation=fake)
    monkeypatch.setattr(system, "ctypes", SimpleNamespace(windll=SimpleNamespace(user32=fake_user32)))
    return fake


@pytest.fixture
def trash(monkeypatch):
    """Sahte send2trash: dosyayı Geri Dönüşüm Kutusu yerine doğrudan siler (geçici klasörde)."""
    sent = []

    def fake(path):
        sent.append(Path(path).name)
        Path(path).unlink()

    monkeypatch.setattr(files, "send2trash", fake)
    return sent


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """Kullanıcı klasörlerini (Desktop, Downloads, ...) geçici klasöre yönlendirir.
    Dosya testleri gerçek Masaüstü/İndirilenler'e asla dokunmaz."""
    home = tmp_path / "home"
    paths = {}
    for name in files.KNOWN_FOLDERS:
        paths[name] = home / name
        paths[name].mkdir(parents=True)

    def fake_get_known_folder(name):
        if name not in paths:
            raise KeyError(name)
        return paths[name]

    monkeypatch.setattr(files, "get_known_folder", fake_get_known_folder)
    return paths


@pytest.fixture
def read_logs():
    """Bu testte yazılan log kayıtlarını liste olarak döndüren fonksiyon."""
    def read():
        events = []
        for log_file in sorted(logger.LOGS_PATH.glob("*.jsonl")):
            for line in log_file.read_text(encoding="utf-8").splitlines():
                events.append(json.loads(line))
        return events
    return read
