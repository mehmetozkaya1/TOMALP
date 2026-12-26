"""Donanım ayarları: ekran parlaklığı, Wi-Fi ve Bluetooth aç/kapat.

Parlaklık Windows'un WMI arayüzüyle (dizüstü ekranı; harici monitörler desteklenmez), Wi-Fi/Bluetooth
Windows.Devices.Radios ile (Eylem Merkezi'ndeki düğmelerin kullandığı yol; yönetici yetkisi gerekmez) değiştirilir.
İşletim sistemi çağrıları `api` nesnesinde; testler onu sahtesiyle değiştirir.
Wi-Fi ya da Bluetooth'u KAPATMAK onay ister (internet / kulaklık bağlantısı kesilir); açmak serbesttir.
"""
import asyncio
import subprocess
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from assistant.tools.registry import register_tool, RiskLevel

BRIGHTNESS_STEP = 20
GET_BRIGHTNESS = "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction Stop | Select-Object -First 1).CurrentBrightness"
SET_BRIGHTNESS = ("$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods -ErrorAction Stop | "
                  "Select-Object -First 1; Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness "
                  "-Arguments @{{Timeout=0; Brightness={level}}} -ErrorAction Stop | Out-Null")
RADIO_NAMES = {"wifi": "Wi-Fi", "bluetooth": "Bluetooth"}


class WindowsHardware:
    """Gerçek Windows çağrıları. Testlerde kullanılmaz."""

    def _powershell(self, command):
        response = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True, text=True, encoding="oem", errors="replace", timeout=20,
        )
        if response.returncode != 0:
            raise OSError("Parlaklık bu ekranda değiştirilemiyor (yalnızca dizüstü ekranı desteklenir). "
                          + response.stderr.strip()[:200])
        return response.stdout.strip()

    def get_brightness(self):
        return int(self._powershell(GET_BRIGHTNESS))

    def set_brightness(self, level):
        self._powershell(SET_BRIGHTNESS.format(level=int(level)))

    async def _radio(self, kind, new_state=None):
        from winrt.windows.devices.radios import Radio, RadioAccessStatus, RadioKind, RadioState
        access = await Radio.request_access_async()
        if access != RadioAccessStatus.ALLOWED:
            raise PermissionError("Windows radyo ayarlarına erişim izni vermedi (Ayarlar > Gizlilik > Radyolar).")
        wanted = RadioKind.WI_FI if kind == "wifi" else RadioKind.BLUETOOTH
        radios = [r for r in await Radio.get_radios_async() if r.kind == wanted]
        if not radios:
            raise OSError(f"Bu bilgisayarda {RADIO_NAMES[kind]} donanımı bulunamadı ya da sürücüsü kapalı.")
        radio = radios[0]
        if new_state is not None:
            status = await radio.set_state_async(RadioState.ON if new_state else RadioState.OFF)
            if status != RadioAccessStatus.ALLOWED:
                raise PermissionError(f"{RADIO_NAMES[kind]} değiştirilemedi (Windows izin vermedi).")
        return radio.state == RadioState.ON

    def get_radio(self, kind):
        return asyncio.run(self._radio(kind))

    def set_radio(self, kind, on):
        return asyncio.run(self._radio(kind, on))


api = WindowsHardware()


class BrightnessParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["set", "up", "down", "get"] = Field(description=(
        f"'set' parlaklığı level'e ayarlar ('parlaklığı %50 yap'); 'up' / 'down' {BRIGHTNESS_STEP} puan artırır / "
        "azaltır ('ekranı biraz aç', 'parlaklığı kıs'); 'get' şu anki parlaklığı söyler."
    ))
    level: int | None = Field(default=None, ge=0, le=100, description="Yalnızca set için: 0-100 arası parlaklık (yüzde).")

    @model_validator(mode="after")
    def _check_level(self):
        if self.action == "set" and self.level is None:
            raise ValueError("set için level (0-100) gerekli.")
        return self


class RadioParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    radio: Literal["wifi", "bluetooth"] = Field(description="'wifi' (Wi-Fi / kablosuz ağ) ya da 'bluetooth'.")
    state: Literal["on", "off", "status"] = Field(description=(
        "'on' açar, 'off' kapatır, 'status' açık mı kapalı mı olduğunu söyler."
    ))


def set_brightness(action, level=None):
    if action == "get":
        return {"brightness": api.get_brightness()}
    before = api.get_brightness()
    if action == "set":
        target = level
    elif action == "up":
        target = min(100, before + BRIGHTNESS_STEP)
    else:
        target = max(0, before - BRIGHTNESS_STEP)
    api.set_brightness(target)
    return {"before": before, "brightness": target}


def radio_risk(args):
    if args.get("state") == "off":
        return RiskLevel.APPROVAL, "Kapatmak bağlantıyı keser."
    return RiskLevel.SAFE, "Açmak ve durum sormak serbest."


def preview_radio(radio, state):
    if radio == "wifi":
        return "Wi-Fi kapatılacak: internet bağlantısı kesilecek. Geri açmak için 'Wi-Fi'yi aç' diyebilirsin."
    return "Bluetooth kapatılacak: kablosuz kulaklık, fare gibi cihazların bağlantısı kesilecek."


def set_radio(radio, state):
    if state == "status":
        return {"radio": RADIO_NAMES[radio], "on": api.get_radio(radio)}
    is_on = api.set_radio(radio, state == "on")
    return {"radio": RADIO_NAMES[radio], "on": is_on, "changed": is_on == (state == "on")}


register_tool(
    name="set_brightness",
    description=(
        "Ekran parlaklığını ayarlar, artırır, azaltır veya söyler (yüzde olarak). Yalnızca dizüstü bilgisayarın "
        "kendi ekranında çalışır; harici monitörde hata verir. 'brightness' yeni parlaklığı, 'before' önceki "
        "parlaklığı gösterir."
    ),
    func=set_brightness,
    risk_level=RiskLevel.SAFE,
    params=BrightnessParams,
    summary="Ekran parlaklığını ayarlar, artırır, azaltır ya da söyler.",
)

register_tool(
    name="set_radio",
    description=(
        "Wi-Fi'yi veya Bluetooth'u açar, kapatır ya da açık olup olmadığını söyler (Ayarlar sayfasını açmaz, "
        "doğrudan değiştirir). Kapatma kullanıcıdan onay ister. 'on' son durumu gösterir. Wi-Fi ağına bağlanmak "
        "veya ağ seçmek için değil; ayar sayfası istenirse open_settings'i kullan."
    ),
    func=set_radio,
    risk_level=RiskLevel.SAFE,
    params=RadioParams,
    preview=preview_radio,
    risk_check=radio_risk,
    summary=("Wi-Fi'yi veya Bluetooth'u doğrudan açar/kapatır ya da durumunu söyler: 'Bluetooth'u aç', "
             "'Wi-Fi'yi kapat', 'Wi-Fi açık mı' (kapatma onay ister)."),
)
