"""Bilgi araçları: hava durumu (Open-Meteo, ücretsiz ve anahtarsız) ve saat/tarih.

Hava durumu için internete yalnızca şehir adı gönderilir.
"""
from datetime import datetime
from typing import Literal

import requests
from pydantic import BaseModel, ConfigDict, Field

from assistant.tools.registry import register_tool, RiskLevel

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SEC = 8
WEEKDAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim",
          "Kasım", "Aralık"]

# WMO hava kodları -> Türkçe
WEATHER_CODES = {
    0: "açık", 1: "çoğunlukla açık", 2: "parçalı bulutlu", 3: "kapalı", 45: "sisli", 48: "kırağılı sis",
    51: "hafif çisenti", 53: "çisenti", 55: "yoğun çisenti", 56: "dondurucu çisenti", 57: "dondurucu çisenti",
    61: "hafif yağmurlu", 63: "yağmurlu", 65: "şiddetli yağmurlu", 66: "dondurucu yağmur", 67: "dondurucu yağmur",
    71: "hafif kar yağışlı", 73: "kar yağışlı", 75: "yoğun kar yağışlı", 77: "kar taneli",
    80: "hafif sağanak", 81: "sağanak", 82: "şiddetli sağanak", 85: "kar sağanağı", 86: "yoğun kar sağanağı",
    95: "gök gürültülü fırtına", 96: "dolulu fırtına", 99: "şiddetli dolulu fırtına",
}
DAY_INDEX = {"today": 0, "tomorrow": 1, "day_after_tomorrow": 2}


def home_city():
    from assistant.llm import load_config
    return (load_config().get("info", {}) or {}).get("home_city", "") or ""


def _get_json(url, params):
    try:
        response = requests.get(url, params=params, timeout=TIMEOUT_SEC)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as e:
        raise ConnectionError(f"Hava durumu servisine ulaşılamadı (internet bağlantısı var mı?): {e}") from None


class GetWeatherParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    city: str = Field(default="", max_length=80, description=(
        "Şehir ya da ilçe adı, örneğin 'İstanbul', 'Kadıköy', 'Berlin'. Kullanıcı şehir söylemediyse boş bırak; "
        "ayarlardaki ev şehri kullanılır."
    ))
    day: Literal["today", "tomorrow", "day_after_tomorrow"] = Field(default="today", description=(
        "'today' bugün / şu an, 'tomorrow' yarın, 'day_after_tomorrow' öbür gün."
    ))


class GetDatetimeParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


def get_weather(city="", day="today"):
    city = (city or "").strip() or home_city()
    if not city:
        raise ValueError("Şehir belirtilmedi ve ayarlarda ev şehri yok. Kullanıcıya hangi şehir olduğunu sor.")
    places = _get_json(GEOCODE_URL, {"name": city, "count": 1, "language": "tr", "format": "json"}).get("results")
    if not places:
        raise ValueError(f"'{city}' adında bir yer bulunamadı.")
    place = places[0]
    data = _get_json(FORECAST_URL, {
        "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto", "forecast_days": 3,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    })
    index = DAY_INDEX[day]
    daily = data["daily"]
    result = {
        "place": ", ".join(x for x in (place.get("name"), place.get("admin1"), place.get("country")) if x),
        "day": day,
        "condition": WEATHER_CODES.get(daily["weather_code"][index], "bilinmiyor"),
        "max_c": round(daily["temperature_2m_max"][index]),
        "min_c": round(daily["temperature_2m_min"][index]),
        "rain_chance_percent": daily["precipitation_probability_max"][index],
    }
    if day == "today":
        current = data["current"]
        result["now"] = {
            "temperature_c": round(current["temperature_2m"]),
            "feels_like_c": round(current["apparent_temperature"]),
            "condition": WEATHER_CODES.get(current["weather_code"], "bilinmiyor"),
            "humidity_percent": current["relative_humidity_2m"],
            "wind_kmh": round(current["wind_speed_10m"]),
        }
    return result


def get_datetime():
    now = datetime.now()
    return {
        "time": now.strftime("%H:%M"),
        "date": f"{now.day} {MONTHS[now.month - 1]} {now.year}",
        "weekday": WEEKDAYS[now.weekday()],
        "iso": now.isoformat(timespec="minutes"),
    }


register_tool(
    name="get_weather",
    description=(
        "Bir şehrin hava durumunu internetten alıp kullanıcıya söyler (tarayıcı açmaz): bugün için şu anki "
        "sıcaklık, hissedilen sıcaklık, durum (yağmurlu, açık ...), nem ve rüzgâr; ayrıca günün en yüksek/en düşük "
        "sıcaklığı ve yağış ihtimali. Yarın ve öbür gün için de tahmin verir. Şehir söylenmediyse ayarlardaki ev "
        "şehri kullanılır; o da yoksa hata verir, kullanıcıya şehri sor. Kullanıcı açıkça internette aramak "
        "isterse web_search'ü kullan."
    ),
    func=get_weather,
    risk_level=RiskLevel.SAFE,
    params=GetWeatherParams,
    summary="Bir şehrin bugünkü, yarınki veya öbür günkü hava durumunu söyler ('hava nasıl', 'yarın yağmur var mı').",
)

register_tool(
    name="get_datetime",
    description=(
        "Bilgisayarın saatine göre şu anki saati (SS:DD), tarihi (gün ay yıl) ve haftanın gününü söyler. "
        "'Saat kaç?', 'Bugün ayın kaçı?', 'Bugün günlerden ne?' gibi sorularda kullan."
    ),
    func=get_datetime,
    risk_level=RiskLevel.SAFE,
    params=GetDatetimeParams,
    summary="Saati, tarihi ve haftanın gününü söyler ('saat kaç', 'bugün günlerden ne').",
)
