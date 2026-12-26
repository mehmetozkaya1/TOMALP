"""Jarvis araçlarının testleri: medya, pencere, uygulama başlatıcı, hatırlatma, bilgi, pano/ekran,
dosya bulma, parlaklık ve Wi-Fi/Bluetooth.

Hiçbiri gerçek işletim sistemine dokunmaz: her test kendi sahte `api`sini kullanır
(conftest gerçeklerini zaten engelliyor).
"""
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from assistant import notify
from assistant.executor import execute
from assistant.tools import desktop, finder, hardware, info, launcher, media, reminders, window
from assistant.tools.textmatch import match_score, normalize
from assistant.tools.window import WindowInfo


# ======================================================================= yardımcılar

def test_normalize_turkish_and_case():
    assert normalize("  Not_Defteri  ") == "not defteri"
    assert normalize("ŞARKI Çalar İĞNE") == "sarki calar igne"
    assert normalize("İstanbul") == normalize("istanbul")


def test_match_score_order():
    assert match_score("spotify", "Spotify") == 1.0
    assert match_score("steam", "Steam Support Center") < match_score("steam", "Steam")
    assert match_score("visual studio", "Visual Studio Code") >= 0.9
    assert match_score("dsicord", "Discord") > 0.6          # harf hatası
    assert match_score("xyz", "Discord") < 0.4


# ======================================================================= medya

class FakeAudio:
    def __init__(self, volume=40, muted=False):
        self.volume, self.muted, self.keys = volume, muted, []

    def get_volume(self):
        return self.volume

    def set_volume(self, percent):
        self.volume = percent

    def is_muted(self):
        return self.muted

    def set_mute(self, muted):
        self.muted = muted

    def press_key(self, vk):
        self.keys.append(vk)


@pytest.fixture
def audio(monkeypatch):
    fake = FakeAudio()
    monkeypatch.setattr(media, "api", fake)
    return fake


def test_set_volume(audio):
    response = execute("media_control", {"action": "set_volume", "level": 25})
    assert response["status"] == "ok"
    assert audio.volume == 25 and response["result"]["before"] == 40


def test_volume_up_down_clamped(audio):
    audio.volume = 95
    assert execute("media_control", {"action": "volume_up"})["result"]["volume"] == 100
    audio.volume = 5
    assert execute("media_control", {"action": "volume_down"})["result"]["volume"] == 0


def test_volume_up_unmutes(audio):
    audio.muted = True
    execute("media_control", {"action": "volume_up"})
    assert audio.muted is False


def test_mute_and_get(audio):
    execute("media_control", {"action": "mute"})
    result = execute("media_control", {"action": "get_volume"})["result"]
    assert result == {"action": "get_volume", "volume": 40, "muted": True}


@pytest.mark.parametrize("action, vk", [("play_pause", 0xB3), ("next", 0xB0), ("previous", 0xB1)])
def test_media_keys(audio, action, vk):
    assert execute("media_control", {"action": action})["status"] == "ok"
    assert audio.keys == [vk]


def test_set_volume_requires_level(audio):
    response = execute("media_control", {"action": "set_volume"})
    assert response["status"] == "error" and "level" in response["error"]
    response = execute("media_control", {"action": "set_volume", "level": 150})
    assert response["status"] == "error"
    assert audio.volume == 40


# ======================================================================= pencere

class FakeWindows:
    def __init__(self, windows):
        self.windows = windows
        self.calls = []

    def list_windows(self):
        return self.windows

    def show(self, hwnd, command):
        self.calls.append(("show", hwnd, command))

    def focus(self, hwnd):
        self.calls.append(("focus", hwnd))

    def work_area(self, hwnd):
        return (0, 0, 1920, 1040)

    def move(self, hwnd, x, y, width, height):
        self.calls.append(("move", hwnd, x, y, width, height))

    def show_desktop(self):
        self.calls.append(("desktop",))


@pytest.fixture
def windows(monkeypatch):
    fake = FakeWindows([
        WindowInfo(1, "Rapor.docx - Word", "WINWORD.EXE", False),
        WindowInfo(2, "YouTube - Google Chrome", "chrome.exe", False),
        WindowInfo(3, "Adsız - Not Defteri", "Notepad.exe", True),
    ])
    monkeypatch.setattr(window, "api", fake)
    return fake


def test_focus_by_alias(windows):
    response = execute("window_control", {"action": "focus", "app": "not defteri"})
    assert response["status"] == "ok"
    assert windows.calls == [("focus", 3)]


def test_focus_by_process_and_title(windows):
    execute("window_control", {"action": "focus", "app": "Chrome"})
    execute("window_control", {"action": "minimize", "app": "rapor"})
    assert windows.calls == [("focus", 2), ("show", 1, window.SW_MINIMIZE)]


def test_snap_left_and_right(windows):
    execute("window_control", {"action": "snap_left", "app": "word"})
    execute("window_control", {"action": "snap_right", "app": "chrome"})
    moves = [c for c in windows.calls if c[0] == "move"]
    assert moves == [("move", 1, 0, 0, 960, 1040), ("move", 2, 960, 0, 960, 1040)]


def test_window_not_found_lists_open_apps(windows):
    response = execute("window_control", {"action": "focus", "app": "spotify"})
    assert response["status"] == "error"
    assert "chrome" in response["error"] and "WINWORD" in response["error"]
    assert windows.calls == []


def test_show_desktop_and_list(windows):
    assert execute("window_control", {"action": "show_desktop"})["status"] == "ok"
    listed = execute("window_control", {"action": "list"})["result"]
    assert windows.calls == [("desktop",)]
    assert listed["count"] == 3 and listed["windows"][2]["minimized"] is True


def test_window_action_requires_app(windows):
    assert execute("window_control", {"action": "maximize"})["status"] == "error"


# ======================================================================= uygulama başlatıcı

APPS = [
    {"name": "Steam", "target": "shell:AppsFolder\\steam"},
    {"name": "Steam Support Center", "target": "shell:AppsFolder\\steamsupport"},
    {"name": "Spotify", "target": "shell:AppsFolder\\spotify"},
    {"name": "Visual Studio Code", "target": "shell:AppsFolder\\code"},
    {"name": "Kayıt Defteri Düzenleyicisi", "target": "shell:AppsFolder\\regedit"},
    {"name": "Windows PowerShell", "target": "shell:AppsFolder\\ps"},
    {"name": "Uninstall Spotify", "target": "shell:AppsFolder\\unins"},
    {"name": "Sistem Bilgisi (System Information)", "target": "shell:AppsFolder\\msinfo"},
]


@pytest.fixture
def start_apps(monkeypatch):
    calls = []

    def fake_query():
        calls.append(1)
        return list(APPS)
    monkeypatch.setattr(launcher, "_query_start_apps", fake_query)
    return calls


def test_open_any_app_best_match(start_apps, startfile):
    response = execute("open_any_app", {"name": "steam"})
    assert response["status"] == "ok"
    assert response["result"]["app"] == "Steam"
    assert startfile.calls == [("shell:AppsFolder\\steam",)]


def test_open_any_app_misspelled(start_apps, startfile):
    response = execute("open_any_app", {"name": "spotfy"})
    assert response["result"]["app"] == "Spotify"


def test_open_any_app_alias(start_apps, startfile):
    assert execute("open_any_app", {"name": "VS Code"})["result"]["app"] == "Visual Studio Code"


def test_open_any_app_caches_list(start_apps, startfile):
    execute("open_any_app", {"name": "steam"})
    execute("open_any_app", {"name": "spotify"})
    assert len(start_apps) == 1


def test_open_any_app_not_found_suggests(start_apps, startfile):
    response = execute("open_any_app", {"name": "photoshop"})
    assert response["status"] == "error" and "bulunamadı" in response["error"]
    assert startfile.calls == []


@pytest.mark.parametrize("name", ["kayıt defteri", "powershell", "uninstall spotify"])
def test_open_any_app_blocks_system_tools(start_apps, startfile, name):
    response = execute("open_any_app", {"name": name})
    assert response["status"] == "rejected"
    assert startfile.calls == []


def test_blocked_words_match_whole_words_only():
    assert launcher.is_blocked("Windows PowerShell ISE")
    assert launcher.is_blocked("Komut İstemi")
    assert not launcher.is_blocked("Sistem Bilgisi (System Information)")   # 'format' sözcük değil
    assert not launcher.is_blocked("Steam")


def test_start_apps_fallback_to_shortcuts(monkeypatch, tmp_path):
    folder = tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Oyunlar"
    folder.mkdir(parents=True)
    (folder / "Minecraft.lnk").write_text("x")
    monkeypatch.setenv("ProgramData", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "yok"))
    monkeypatch.setattr(launcher, "_query_start_apps", lambda: (_ for _ in ()).throw(OSError("yok")))
    apps = launcher.installed_apps(refresh=True)
    assert [a["name"] for a in apps] == ["Minecraft"]


def test_query_start_apps_parses_json(fake_run):
    fake_run.stdout = '[{"Name":"Steam","AppID":"Valve.Steam"},{"Name":"Not Defteri","AppID":"np"}]'
    apps = launcher._query_start_apps()
    assert apps[0] == {"name": "Steam", "target": "shell:AppsFolder\\Valve.Steam"}
    assert fake_run.commands[0][0] == "powershell"
    fake_run.stdout = '{"Name":"Tek","AppID":"t"}'                       # tek uygulama: nesne gelir
    assert launcher._query_start_apps() == [{"name": "Tek", "target": "shell:AppsFolder\\t"}]


# ======================================================================= hatırlatma

@pytest.fixture
def tasks(monkeypatch):
    """Sahte schtasks: komutları ve oluşturulan görevin XML'ini kaydeder."""
    log = SimpleNamespace(calls=[], xml=[], code=0)

    def fake(args):
        log.calls.append(args)
        if "/xml" in args:
            log.xml.append(Path(args[args.index("/xml") + 1]).read_text(encoding="utf-16"))
        return log.code, "ok"
    monkeypatch.setattr(reminders, "_schtasks", fake)
    return log


def test_set_reminder_in_minutes(tasks):
    before = datetime.now()
    response = execute("set_reminder", {"message": "çay demlendi", "in_minutes": 10})
    assert response["status"] == "ok"
    result = response["result"]
    store = reminders.load_store()
    due = datetime.fromisoformat(store[result["id"]]["due"])
    assert timedelta(minutes=9) < due - before < timedelta(minutes=11)
    assert store[result["id"]]["message"] == "çay demlendi"
    args = tasks.calls[0]
    assert args[0] == "/create" and args[2] == f"\\TOMALP\\Hatirlatma_{result['id']}"
    xml = tasks.xml[0]
    assert f"-m assistant.notify {result['id']}" in xml
    assert due.strftime("%Y-%m-%dT%H:%M:%S") in xml
    assert "<StartWhenAvailable>true</StartWhenAvailable>" in xml
    assert not any(Path(a).exists() for a in args if a.endswith(".xml"))        # geçici XML silindi


def test_compute_due_passed_time_moves_to_tomorrow():
    now = datetime(2026, 12, 27, 22, 0)
    due, note = reminders.compute_due(at_time="09:00", now=now)
    assert due == datetime(2026, 12, 28, 9, 0) and "yarın" in note
    due, note = reminders.compute_due(at_time="23:30", now=now)
    assert due == datetime(2026, 12, 27, 23, 30) and note == ""
    due, _ = reminders.compute_due(at_time="23:30", day="tomorrow", now=now)
    assert due == datetime(2026, 12, 28, 23, 30)


def test_describe_time():
    now = datetime(2026, 12, 27, 10, 0)
    assert reminders.describe_time(datetime(2026, 12, 27, 18, 5), now) == "bugün 18:05"
    assert reminders.describe_time(datetime(2026, 12, 28, 9, 0), now) == "yarın 09:00"
    assert reminders.describe_time(datetime(2026, 12, 30, 9, 0), now) == "30.12 Çarşamba 09:00"


@pytest.mark.parametrize("args", [
    {"message": "x"},                                              # zaman yok
    {"message": "x", "in_minutes": 5, "at_time": "10:00"},         # ikisi birden
    {"message": "x", "at_time": "25:00"},
    {"message": "x", "in_minutes": 0},
])
def test_set_reminder_invalid(tasks, args):
    assert execute("set_reminder", args)["status"] == "error"
    assert tasks.calls == []


def test_set_reminder_schedule_failure_not_saved(tasks):
    tasks.code = 1
    response = execute("set_reminder", {"message": "x", "in_minutes": 5})
    assert response["status"] == "error" and "zamanlanamadı" in response["error"]
    assert reminders.load_store() == {}


def test_list_and_cancel_reminders(tasks):
    a = execute("set_reminder", {"message": "Toplantı", "in_minutes": 30})["result"]["id"]
    execute("set_reminder", {"message": "İlaç", "in_minutes": 60})
    listed = execute("list_reminders", {})["result"]
    assert [r["message"] for r in listed["reminders"]] == ["Toplantı", "İlaç"]

    response = execute("cancel_reminder", {"which": "toplanti"})          # Türkçe harfsiz de bulur
    assert response["result"]["cancelled"] == ["Toplantı"]
    assert ["/delete", "/tn", f"\\TOMALP\\Hatirlatma_{a}", "/f"] in tasks.calls
    assert execute("cancel_reminder", {"which": "all"})["result"]["count"] == 1
    assert reminders.load_store() == {}


def test_cancel_unknown_reminder(tasks):
    response = execute("cancel_reminder", {"which": "yok"})
    assert response["status"] == "error" and "hiç hatırlatma yok" in response["error"]


def test_list_drops_past_reminders(tasks):
    reminders.save_store({
        "old": {"message": "eski", "due": (datetime.now() - timedelta(hours=2)).isoformat()},
        "new": {"message": "yeni", "due": (datetime.now() + timedelta(hours=2)).isoformat()},
    })
    assert execute("list_reminders", {})["result"]["count"] == 1
    assert list(reminders.load_store()) == ["new"]


def test_notify_shows_and_removes(monkeypatch):
    reminders.save_store({"abc123": {"message": "fırını kapat", "due": datetime.now().isoformat()}})
    shown, spoken = [], []
    monkeypatch.setattr(notify, "show_toast", shown.append)
    monkeypatch.setattr(notify, "speak", spoken.append)
    assert notify.main(["abc123"]) == 0
    assert shown == ["fırını kapat"] and spoken == ["fırını kapat"]
    assert reminders.load_store() == {}
    assert notify.main(["abc123"]) == 0                     # iptal edilmiş / tekrar: sessizce çıkar
    assert shown == ["fırını kapat"]


def test_notify_falls_back_to_message_box(monkeypatch):
    boxes = []
    monkeypatch.setattr(notify, "show_toast", lambda m: (_ for _ in ()).throw(OSError("toast yok")))
    monkeypatch.setattr(notify, "show_message_box", boxes.append)
    monkeypatch.setattr(notify, "speak", lambda m: pytest.fail("ileti kutusundan sonra konuşmamalı"))
    notify.notify("deneme")
    assert boxes == ["deneme"]


def test_toast_xml_escapes_message():
    assert "&lt;b&gt; &amp; x" in notify.toast_xml("<b> & x")


# ======================================================================= bilgi

class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


GEO = {"results": [{"name": "İstanbul", "admin1": "İstanbul", "country": "Türkiye", "latitude": 41.0, "longitude": 29.0}]}
FORECAST = {
    "current": {"temperature_2m": 11.6, "apparent_temperature": 9.2, "relative_humidity_2m": 80,
                "weather_code": 61, "wind_speed_10m": 14.4},
    "daily": {"weather_code": [61, 0, 3], "temperature_2m_max": [12.4, 14.0, 9.6],
              "temperature_2m_min": [7.5, 6.0, 4.1], "precipitation_probability_max": [90, 5, 20]},
}


@pytest.fixture
def weather_api(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append((url, params))
        return FakeResponse(GEO if "geocoding" in url else FORECAST)
    monkeypatch.setattr(info.requests, "get", fake_get)
    return calls


def test_weather_today(weather_api):
    result = execute("get_weather", {"city": "İstanbul"})["result"]
    assert result["place"] == "İstanbul, İstanbul, Türkiye"
    assert result["now"] == {"temperature_c": 12, "feels_like_c": 9, "condition": "hafif yağmurlu",
                             "humidity_percent": 80, "wind_kmh": 14}
    assert result["max_c"] == 12 and result["rain_chance_percent"] == 90
    assert weather_api[0][1]["name"] == "İstanbul"


def test_weather_tomorrow(weather_api):
    result = execute("get_weather", {"city": "Ankara", "day": "tomorrow"})["result"]
    assert result["condition"] == "açık" and result["min_c"] == 6 and "now" not in result


def test_weather_uses_home_city_or_asks(weather_api, monkeypatch):
    monkeypatch.setattr(info, "home_city", lambda: "İzmir")
    execute("get_weather", {})
    assert weather_api[0][1]["name"] == "İzmir"
    monkeypatch.setattr(info, "home_city", lambda: "")
    response = execute("get_weather", {})
    assert response["status"] == "error" and "şehir" in response["error"].lower()


def test_weather_unknown_place(monkeypatch):
    monkeypatch.setattr(info.requests, "get", lambda *a, **k: FakeResponse({}))
    assert "bulunamadı" in execute("get_weather", {"city": "Xyzabad"})["error"]


def test_weather_offline(monkeypatch):
    def offline(*a, **k):
        raise info.requests.ConnectionError("ağ yok")
    monkeypatch.setattr(info.requests, "get", offline)
    response = execute("get_weather", {"city": "Bursa"})
    assert response["status"] == "error" and "internet" in response["error"]


def test_get_datetime():
    result = execute("get_datetime", {})["result"]
    now = datetime.now()
    assert result["weekday"] == info.WEEKDAYS[now.weekday()]
    assert str(now.year) in result["date"] and ":" in result["time"]


# ======================================================================= pano ve ekran görüntüsü

class FakeDesktop:
    def __init__(self, text=""):
        self.text = text
        self.shots = []

    def get_clipboard(self):
        return self.text

    def set_clipboard(self, text):
        self.text = text

    def screenshot(self, path):
        Path(path).write_bytes(b"png")
        self.shots.append(Path(path))
        return (1920, 1080)


@pytest.fixture
def fake_desktop(monkeypatch):
    fake = FakeDesktop("Merhaba dünya")
    monkeypatch.setattr(desktop, "api", fake)
    return fake


def test_clipboard_read_write(fake_desktop):
    result = execute("clipboard", {"action": "read"})["result"]
    assert result["text"] == "Merhaba dünya" and result["empty"] is False
    execute("clipboard", {"action": "write", "text": "kopya"})
    assert fake_desktop.text == "kopya"
    assert execute("clipboard", {"action": "write"})["status"] == "error"


def test_clipboard_long_text_truncated(fake_desktop):
    fake_desktop.text = "a" * (desktop.MAX_CLIPBOARD_CHARS + 50)
    result = execute("clipboard", {"action": "read"})["result"]
    assert result["truncated"] is True and len(result["text"]) == desktop.MAX_CLIPBOARD_CHARS


def test_screenshot_saved_in_pictures(fake_desktop, folders, startfile):
    result = execute("take_screenshot", {})["result"]
    shot = fake_desktop.shots[0]
    assert shot.parent == folders["Pictures"] / "Screenshots" and shot.exists()
    assert result["file"] == shot.name and startfile.calls == []
    execute("take_screenshot", {"open_after": True})
    assert len(startfile.calls) == 1


# ======================================================================= dosya bulma / açma

def _touch(path, days_ago=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x")
    stamp = time.time() - days_ago * 86400
    os.utime(path, (stamp, stamp))
    return path


def test_find_files_by_name_type_and_age(folders):
    _touch(folders["Downloads"] / "Faturalar" / "Fatura_Aralik.pdf", days_ago=2)
    _touch(folders["Downloads"] / "fatura_eski.pdf", days_ago=40)
    _touch(folders["Documents"] / "fatura notlari.docx", days_ago=1)
    _touch(folders["Desktop"] / "resim.png")

    result = execute("find_files", {"query": "fatura", "extension": "pdf"})["result"]
    assert [i["name"] for i in result["items"]] == ["Fatura_Aralik.pdf", "fatura_eski.pdf"]
    assert result["items"][0]["folder"] == "Downloads"
    assert result["items"][0]["path"] == str(Path("Faturalar") / "Fatura_Aralik.pdf")

    recent = execute("find_files", {"query": "fatura", "modified_within_days": 7})["result"]
    assert [i["name"] for i in recent["items"]] == ["fatura notlari.docx", "Fatura_Aralik.pdf"]   # en yeni önce

    only_desktop = execute("find_files", {"extension": ".PNG", "folder": "Desktop"})["result"]
    assert [i["name"] for i in only_desktop["items"]] == ["resim.png"]


def test_find_files_turkish_insensitive(folders):
    _touch(folders["Music"] / "Şarkı Listesi.txt")
    assert execute("find_files", {"query": "sarki"})["result"]["total"] == 1


def test_find_files_needs_a_criterion(folders):
    assert execute("find_files", {})["status"] == "error"


def test_find_files_skips_hidden_and_dev_folders(folders):
    _touch(folders["Documents"] / "proje" / "node_modules" / "rapor.js")
    _touch(folders["Documents"] / ".gizli" / "rapor.txt")
    _touch(folders["Documents"] / "proje" / "rapor.txt")
    assert execute("find_files", {"query": "rapor"})["result"]["total"] == 1


def test_open_file_and_folder(folders, startfile):
    target = _touch(folders["Documents"] / "Raporlar" / "Rapor.docx")
    response = execute("open_file", {"folder": "Documents", "path": "Raporlar\\Rapor.docx"})
    assert response["status"] == "ok" and startfile.calls == [(target,)]
    execute("open_file", {"folder": "Downloads"})
    assert startfile.calls[1] == (folders["Downloads"],)


def test_open_file_blocks_programs(folders, startfile):
    _touch(folders["Downloads"] / "setup.exe")
    _touch(folders["Downloads"] / "temizle.PS1")
    for name in ("setup.exe", "temizle.PS1"):
        response = execute("open_file", {"folder": "Downloads", "path": name})
        assert response["status"] == "rejected"
    assert startfile.calls == []


def test_open_file_cannot_escape_folder(folders, startfile):
    response = execute("open_file", {"folder": "Documents", "path": "..\\..\\Windows\\notepad.exe"})
    assert response["status"] == "rejected"
    assert startfile.calls == []


def test_open_file_missing(folders, startfile):
    assert "bulunamadı" in execute("open_file", {"folder": "Desktop", "path": "yok.pdf"})["error"]


# ======================================================================= parlaklık, Wi-Fi, Bluetooth

class FakeHardware:
    def __init__(self):
        self.brightness = 60
        self.radios = {"wifi": True, "bluetooth": False}
        self.set_calls = []

    def get_brightness(self):
        return self.brightness

    def set_brightness(self, level):
        self.brightness = level

    def get_radio(self, kind):
        return self.radios[kind]

    def set_radio(self, kind, on):
        self.set_calls.append((kind, on))
        self.radios[kind] = on
        return on


@pytest.fixture
def hw(monkeypatch):
    fake = FakeHardware()
    monkeypatch.setattr(hardware, "api", fake)
    return fake


def test_brightness(hw):
    assert execute("set_brightness", {"action": "set", "level": 30})["result"] == {"before": 60, "brightness": 30}
    hw.brightness = 90
    assert execute("set_brightness", {"action": "up"})["result"]["brightness"] == 100
    assert execute("set_brightness", {"action": "get"})["result"] == {"brightness": 100}
    assert execute("set_brightness", {"action": "set"})["status"] == "error"


def test_brightness_powershell_command_uses_int(fake_run):
    hardware.WindowsHardware().set_brightness(42)
    command = fake_run.commands[0][-1]
    assert "Brightness=42}" in command and "WmiSetBrightness" in command


def test_radio_on_needs_no_approval(hw, no):
    response = execute("set_radio", {"radio": "bluetooth", "state": "on"}, approver=no)
    assert response["status"] == "ok" and not no.asked
    assert hw.set_calls == [("bluetooth", True)]


def test_radio_off_needs_approval(hw, no, yes):
    response = execute("set_radio", {"radio": "wifi", "state": "off"}, approver=no)
    assert response["status"] == "rejected" and hw.set_calls == []
    assert "internet bağlantısı kesilecek" in no.last_reason

    response = execute("set_radio", {"radio": "wifi", "state": "off"}, approver=yes)
    assert response["status"] == "ok" and response["result"]["on"] is False
    assert hw.set_calls == [("wifi", False)]


def test_radio_off_without_approver_is_rejected(hw):
    assert execute("set_radio", {"radio": "wifi", "state": "off"})["status"] == "rejected"
    assert hw.set_calls == []


def test_radio_status(hw):
    assert execute("set_radio", {"radio": "wifi", "state": "status"})["result"] == {"radio": "Wi-Fi", "on": True}
