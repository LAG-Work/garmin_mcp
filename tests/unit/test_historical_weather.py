import json
from unittest.mock import MagicMock

import pytest
import requests
from mcp.server.fastmcp import FastMCP

from garmin_mcp import _ToolFilter, historical_weather

TOOL = "get_historical_weather"
ARGS = {
    "latitude": -17.78, "longitude": -63.18,
    "start_date": "2025-11-01", "end_date": "2025-11-01",
    "hourly": "temperature_2m", "timezone": "America/La_Paz",
}


@pytest.fixture
def app():
    server = FastMCP("weather test")
    historical_weather.register_tools(_ToolFilter(server, {TOOL}, set()))
    return server


@pytest.fixture
def http(monkeypatch):
    session = MagicMock()
    monkeypatch.setattr(historical_weather.requests, "Session", lambda: session)
    client = session.__enter__.return_value
    response = client.get.return_value.__enter__.return_value
    response.status_code = 200
    return client, response


async def invoke(app, **changes):
    content = await app.call_tool(TOOL, {**ARGS, **changes})
    return json.loads(content[0].text)


async def test_returns_the_original_archive_data_without_credentials(app, http):
    client, response = http
    data = {"hourly": {"time": ["2025-11-01T00:00"], "temperature_2m": [21.4]}}
    response.iter_content.return_value = [json.dumps(data).encode()]
    assert await invoke(app) == {"ok": True, "data": data}
    client.get.assert_called_once_with(
        historical_weather.ARCHIVE_URL, params={**ARGS, "wind_speed_unit": "kmh"},
        headers={"Accept": "application/json"}, timeout=(3, 5),
        stream=True, allow_redirects=False,
    )
    assert client.trust_env is False


@pytest.mark.parametrize("changes", [
    {"latitude": 91}, {"start_date": "2025-02-29"},
    {"end_date": "2025-12-02"}, {"hourly": "temperature_2m&next=secret"},
    {"wind_speed_unit": "rpm"}, {"timezone": "Europe//Paris"},
])
async def test_rejects_invalid_queries_before_network(app, http, changes):
    client, _ = http
    assert (await invoke(app, **changes))["error"] == "invalid_weather_arguments"
    client.get.assert_not_called()


async def test_upstream_failures_are_bounded_and_sanitized(app, http, monkeypatch):
    client, response = http
    response.status_code = 429
    assert await invoke(app) == {"ok": False, "error": "open_meteo_http_error", "http_status": 429}
    response.iter_content.assert_not_called()
    response.status_code = 200
    monkeypatch.setattr(historical_weather, "MAX_RESPONSE_BYTES", 256)
    response.iter_content.return_value = [b" " * 257]
    assert (await invoke(app))["error"] == "weather_response_too_large"
    response.iter_content.return_value = [b'{"hourly":{"time":["2025-11-01T00:00"]}}']
    assert (await invoke(app))["error"] == "incomplete_weather_response"
    client.get.side_effect = requests.ConnectionError("internal detail")
    assert (await invoke(app))["error"] == "weather_network_error"


async def test_tool_respects_explicit_allowlist():
    server = FastMCP("filtered")
    historical_weather.register_tools(_ToolFilter(server, {"get_activities"}, set()))
    assert await server.list_tools() == []
