from __future__ import annotations
import httpx
from datetime import datetime
from loguru import logger
from core.models import WeatherData

OPEN_METEO_API = "https://api.open-meteo.com/v1/forecast"

# Approximate coordinates for common stadiums / cities
CITY_COORDS = {
    "london": (51.5074, -0.1278),
    "manchester": (53.4808, -2.2426),
    "madrid": (40.4168, -3.7038),
    "barcelona": (41.3851, 2.1734),
    "munich": (48.1351, 11.5820),
    "milan": (45.4642, 9.1900),
    "paris": (48.8566, 2.3522),
    "amsterdam": (52.3676, 4.9041),
    "lisbon": (38.7169, -9.1395),
    "nairobi": (-1.2921, 36.8219),
}


async def get_weather(venue_city: str, kick_off: datetime) -> WeatherData:
    """
    Fetch forecast weather for a venue at kick-off time.
    Uses Open-Meteo (completely free, no API key required).
    Falls back to default WeatherData on any error.
    """
    coords = None
    city_lower = venue_city.lower()
    for city, coord in CITY_COORDS.items():
        if city in city_lower:
            coords = coord
            break

    if not coords:
        return WeatherData()

    lat, lon = coords
    date_str = kick_off.strftime("%Y-%m-%d")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                OPEN_METEO_API,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "hourly": "precipitation,windspeed_10m",
                    "start_date": date_str,
                    "end_date": date_str,
                    "timezone": "UTC",
                },
            )
            resp.raise_for_status()
            data = resp.json()

        hourly = data.get("hourly", {})
        times = hourly.get("time", [])
        wind = hourly.get("windspeed_10m", [])
        rain = hourly.get("precipitation", [])

        # Find the hour closest to kick-off
        target_hour = kick_off.strftime("%Y-%m-%dT%H:00")
        idx = 0
        for i, t in enumerate(times):
            if t == target_hour:
                idx = i
                break

        wind_kmh = float(wind[idx]) if wind else 0.0
        rain_mm = float(rain[idx]) if rain else 0.0

        is_adverse = wind_kmh > 40 or rain_mm > 5.0

        condition = "clear"
        if rain_mm > 5.0:
            condition = "rain"
        elif wind_kmh > 40:
            condition = "wind"

        return WeatherData(
            condition=condition,
            wind_kmh=wind_kmh,
            rain_mm=rain_mm,
            is_adverse=is_adverse,
        )

    except Exception as e:
        logger.debug(f"open_meteo failed for {venue_city}: {e}")
        return WeatherData()
