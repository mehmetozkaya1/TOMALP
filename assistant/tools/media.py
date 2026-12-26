"""Medya ve ses: ses seviyesi, sessiz, oynat/durdur, sonraki/önceki parça.

İşletim sistemi çağrıları `api` nesnesinde toplanır; testler onu sahtesiyle değiştirir
(conftest gerçek `api`yi engeller, testte hoparlörün sesi asla değişmez).
"""
import ctypes
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from assistant.tools.registry import register_tool, RiskLevel

VOLUME_STEP = 10            # "sesi aç / kıs" denince kaç puan değişir

# Klavyedeki medya tuşları (Spotify, YouTube, Windows Medya Oynatıcı hepsi bunları dinler)
MEDIA_KEYS = {
    "play_pause": 0xB3,
    "next": 0xB0,
    "previous": 0xB1,
    "stop": 0xB2,
}
KEYEVENTF_KEYUP = 0x0002


class WindowsAudio:
    """Gerçek Windows çağrıları. Testlerde kullanılmaz."""

    def _endpoint(self):
        import comtypes
        try:
            comtypes.CoInitialize()          # arayüzün iş parçacığında COM açık olmayabilir
        except OSError:
            pass
        from pycaw.pycaw import AudioUtilities
        return AudioUtilities.GetSpeakers().EndpointVolume

    def get_volume(self):
        return round(self._endpoint().GetMasterVolumeLevelScalar() * 100)

    def set_volume(self, percent):
        self._endpoint().SetMasterVolumeLevelScalar(percent / 100, None)

    def is_muted(self):
        return bool(self._endpoint().GetMute())

    def set_mute(self, muted):
        self._endpoint().SetMute(1 if muted else 0, None)

    def press_key(self, vk):
        user32 = ctypes.windll.user32
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


api = WindowsAudio()


class MediaControlParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["set_volume", "volume_up", "volume_down", "mute", "unmute", "get_volume",
                    "play_pause", "next", "previous", "stop"] = Field(description=(
        "'set_volume' ses seviyesini level'e ayarlar ('sesi %30 yap'); 'volume_up' / 'volume_down' sesi "
        f"{VOLUME_STEP} puan açar / kısar ('sesi aç', 'biraz kıs'); 'mute' sesi kapatır ('sessize al'); "
        "'unmute' sesi geri açar; 'get_volume' şu anki ses seviyesini söyler; 'play_pause' müziği/videoyu "
        "oynatır ya da duraklatır ('müziği durdur', 'devam ettir'); 'next' sonraki parça; 'previous' önceki "
        "parça; 'stop' çalmayı tamamen durdurur."
    ))
    level: int | None = Field(default=None, ge=0, le=100, description=(
        "Yalnızca set_volume için: 0-100 arası ses seviyesi (yüzde). Diğer işlemlerde yazma."
    ))

    @model_validator(mode="after")
    def _check_level(self):
        if self.action == "set_volume" and self.level is None:
            raise ValueError("set_volume için level (0-100) gerekli.")
        return self


def media_control(action, level=None):
    if action in MEDIA_KEYS:
        api.press_key(MEDIA_KEYS[action])
        return {"action": action, "done": True}

    if action == "get_volume":
        return {"action": action, "volume": api.get_volume(), "muted": api.is_muted()}
    if action == "mute":
        api.set_mute(True)
        return {"action": action, "muted": True}
    if action == "unmute":
        api.set_mute(False)
        return {"action": action, "muted": False, "volume": api.get_volume()}

    before = api.get_volume()
    if action == "set_volume":
        target = level
    elif action == "volume_up":
        target = min(100, before + VOLUME_STEP)
    else:
        target = max(0, before - VOLUME_STEP)
    api.set_volume(target)
    if target > 0 and api.is_muted():       # sessizdeyken "sesi aç" denirse sessizi de kaldır
        api.set_mute(False)
    return {"action": action, "before": before, "volume": target}


register_tool(
    name="media_control",
    description=(
        "Bilgisayarın sesini ve çalan medyayı kontrol eder. Ses seviyesini ayarlar, açar, kısar, sessize alır; "
        "çalan müziği veya videoyu (Spotify, YouTube, medya oynatıcı) oynatır/duraklatır, sonraki veya önceki "
        "parçaya geçer. Sonuçta 'volume' yeni ses seviyesini (yüzde), 'before' önceki seviyeyi, 'muted' sessizde "
        "olup olmadığını gösterir. Medya tuşları hangi uygulamanın çaldığını bilmez; bir şey çalmıyorsa etkisi olmaz."
    ),
    func=media_control,
    risk_level=RiskLevel.SAFE,
    params=MediaControlParams,
    summary=(
        "Ses seviyesini söyler ('ses kaçta'), ayarlar, açar, kısar, sessize alır; çalan müziği oynatır, duraklatır, "
        "sonraki/önceki parçaya geçer."
    ),
)
