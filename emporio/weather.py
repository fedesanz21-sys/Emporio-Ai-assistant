"""Weather from Open-Meteo (free, no account or key needed)."""

from __future__ import annotations

from typing import Any

import requests

from .config import settings

# WMO weather codes -> (English, Spanish, icon name)
_CODES: dict[int, tuple[str, str, str]] = {
    0: ("Clear sky", "Despejado", "clear"),
    1: ("Mostly clear", "Mayormente despejado", "clear"),
    2: ("Partly cloudy", "Parcialmente nublado", "partly"),
    3: ("Overcast", "Nublado", "cloud"),
    45: ("Fog", "Niebla", "fog"),
    48: ("Freezing fog", "Niebla helada", "fog"),
    51: ("Light drizzle", "Llovizna ligera", "rain"),
    53: ("Drizzle", "Llovizna", "rain"),
    55: ("Heavy drizzle", "Llovizna intensa", "rain"),
    56: ("Freezing drizzle", "Llovizna helada", "rain"),
    57: ("Freezing drizzle", "Llovizna helada", "rain"),
    61: ("Light rain", "Lluvia ligera", "rain"),
    63: ("Rain", "Lluvia", "rain"),
    65: ("Heavy rain", "Lluvia fuerte", "rain"),
    66: ("Freezing rain", "Lluvia helada", "rain"),
    67: ("Freezing rain", "Lluvia helada", "rain"),
    71: ("Light snow", "Nieve ligera", "snow"),
    73: ("Snow", "Nieve", "snow"),
    75: ("Heavy snow", "Nieve intensa", "snow"),
    77: ("Snow grains", "Granizo fino", "snow"),
    80: ("Light showers", "Chubascos ligeros", "rain"),
    81: ("Showers", "Chubascos", "rain"),
    82: ("Violent showers", "Chubascos fuertes", "rain"),
    85: ("Snow showers", "Chubascos de nieve", "snow"),
    86: ("Heavy snow showers", "Chubascos de nieve fuertes", "snow"),
    95: ("Thunderstorm", "Tormenta", "storm"),
    96: ("Thunderstorm with hail", "Tormenta con granizo", "storm"),
    99: ("Thunderstorm with hail", "Tormenta con granizo", "storm"),
}


def describe(code: int) -> tuple[str, str, str]:
    return _CODES.get(int(code), ("Unknown", "Desconocido", "cloud"))


def forecast(days: int = 3) -> dict[str, Any]:
    days = max(1, min(int(days), 7))
    resp = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": settings.latitude,
            "longitude": settings.longitude,
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,"
            "weather_code,is_day,wind_speed_10m,precipitation",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
            "precipitation_probability_max,sunrise,sunset",
            "timezone": "auto",
            "forecast_days": days,
        },
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    cur = data["current"]
    en, es, icon = describe(cur["weather_code"])
    daily = data["daily"]
    out_days = []
    for i, day in enumerate(daily["time"]):
        d_en, d_es, d_icon = describe(daily["weather_code"][i])
        out_days.append(
            {
                "date": day,
                "summary": d_en,
                "summary_es": d_es,
                "icon": d_icon,
                "max": round(daily["temperature_2m_max"][i]),
                "min": round(daily["temperature_2m_min"][i]),
                "rain_chance": daily["precipitation_probability_max"][i],
                "sunrise": daily["sunrise"][i][-5:],
                "sunset": daily["sunset"][i][-5:],
            }
        )
    return {
        "city": settings.city,
        "now": {
            "temp": round(cur["temperature_2m"]),
            "feels_like": round(cur["apparent_temperature"]),
            "humidity": cur["relative_humidity_2m"],
            "wind_kmh": round(cur["wind_speed_10m"]),
            "summary": en,
            "summary_es": es,
            "icon": icon,
            "is_day": bool(cur["is_day"]),
        },
        "days": out_days,
    }
