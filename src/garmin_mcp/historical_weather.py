"""Read hourly data from the public Open-Meteo historical archive."""

import json
import re
from datetime import date

import requests

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
MAX_RESPONSE_BYTES = 240 * 1024


def configure(_garmin_client):
    """This module does not use a Garmin client."""


def _archive_query(latitude, longitude, start_date, end_date, hourly, timezone, wind_speed_unit):
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("Coordenadas fuera de rango.")
    if not all(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
               for value in (start_date, end_date)):
        raise ValueError("Fechas inválidas (AAAA-MM-DD).")
    days = (date.fromisoformat(end_date) - date.fromisoformat(start_date)).days + 1
    if not 1 <= days <= 31:
        raise ValueError("El rango debe cubrir entre 1 y 31 días.")
    if len(hourly) > 500 or not re.fullmatch(r"[a-z0-9_]+(?:,[a-z0-9_]+){0,23}", hourly):
        raise ValueError("Indica variables horarias separadas por comas.")
    if len(timezone) > 80 or not re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", timezone):
        raise ValueError("Zona horaria inválida.")
    if wind_speed_unit not in {"kmh", "ms", "mph", "kn"}:
        raise ValueError("Unidad de viento inválida.")
    return {
        "latitude": latitude, "longitude": longitude,
        "start_date": start_date, "end_date": end_date, "hourly": hourly,
        "timezone": timezone, "wind_speed_unit": wind_speed_unit,
    }


def _weather_result(query):
    try:
        with requests.Session() as session:
            session.trust_env = False
            with session.get(
                ARCHIVE_URL, params=query, headers={"Accept": "application/json"},
                timeout=(3, 5), stream=True, allow_redirects=False,
            ) as response:
                if response.status_code != 200:
                    return {"ok": False, "error": "open_meteo_http_error", "http_status": response.status_code}
                body = bytearray()
                for chunk in response.iter_content(chunk_size=8192):
                    if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                        return {"ok": False, "error": "weather_response_too_large"}
                    body.extend(chunk)
        data = json.loads(body)
    except requests.RequestException:
        return {"ok": False, "error": "weather_network_error"}
    except (UnicodeError, ValueError):
        return {"ok": False, "error": "invalid_weather_response"}

    series = data.get("hourly") if isinstance(data, dict) else None
    times = series.get("time") if isinstance(series, dict) else None
    if not isinstance(times, list) or not times:
        return {"ok": False, "error": "invalid_weather_response"}
    if any(not isinstance(series.get(name), list) or len(series[name]) != len(times)
           for name in query["hourly"].split(",")):
        return {"ok": False, "error": "incomplete_weather_response"}
    return {"ok": True, "data": data}


def register_tools(app):
    @app.tool()
    def get_historical_weather(
        latitude: float, longitude: float, start_date: str, end_date: str,
        hourly: str, timezone: str, wind_speed_unit: str = "kmh",
    ) -> str:
        """Consulta clima horario del archivo histórico de Open-Meteo."""
        try:
            query = _archive_query(
                latitude, longitude, start_date, end_date, hourly, timezone, wind_speed_unit,
            )
        except ValueError:
            return json.dumps({"ok": False, "error": "invalid_weather_arguments"})
        return json.dumps(_weather_result(query), ensure_ascii=False, separators=(",", ":"))

    return app
