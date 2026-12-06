import asyncio
import json
import sys
from types import SimpleNamespace

import httpx
import pytest

from teknews.collector import (_backoff, _parse_feed_sync, _safe_exception,
                               _source_get, load_sources)


def test_load_sources_filters_explicitly_disabled_sources(tmp_path):
    config = tmp_path / "sources.yaml"
    config.write_text(
        "sources:\n"
        "  - {name: active, type: rss, url: 'https://example.com/feed'}\n"
        "  - {name: paused, type: rss, enabled: false, url: 'https://example.com/paused'}\n",
        encoding="utf-8",
    )
    assert [source["name"] for source in load_sources(str(config))] == ["active"]


def test_rss_summary_is_converted_to_visible_text_before_queueing(monkeypatch):
    entry = {
        "title": "Camera news",
        "link": "https://example.org/camera",
        "summary": (
            '<p>بودجه برای دوربین حرفه‌ای کافی است.</p>'
            '<p>The post Camera news appeared first on Example.</p>'
        ),
    }
    fake_feedparser = SimpleNamespace(
        parse=lambda _payload: SimpleNamespace(entries=[entry]))
    monkeypatch.setitem(sys.modules, "feedparser", fake_feedparser)
    items = _parse_feed_sync(b"rss", {"name": "test", "type": "rss", "lang": "en"})
    assert len(items) == 1
    assert "بودجه برای دوربین حرفه‌ای" in items[0].text
    assert "<p" not in items[0].text.lower()
    assert "appeared first on" not in items[0].text.lower()


def test_source_get_proxy_keeps_api_url_out_of_request_path(monkeypatch):
    monkeypatch.setenv("TEKNEWS_PROXY_URL", "https://proxy.example/functions/v1/teknews-source-proxy")
    monkeypatch.setenv("TEKNEWS_PROXY_TOKEN", "unit-test-proxy-token")
    seen = {}

    async def handler(request):
        seen["request"] = request
        return httpx.Response(200, content=b"ok", request=request)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            response = await _source_get(
                client,
                "https://newsdata.io/api/1/latest",
                params={"apikey": "provider-secret", "category": "technology"},
            )
            return response.text

    assert asyncio.run(run()) == "ok"
    request = seen["request"]
    assert str(request.url) == "https://proxy.example/functions/v1/teknews-source-proxy"
    assert request.headers["x-teknews-proxy-key"] == "unit-test-proxy-token"
    assert "provider-secret" not in str(request.url)
    assert json.loads(request.content)["url"].startswith("https://newsdata.io/api/1/latest?")
    assert "provider-secret" in json.loads(request.content)["url"]


def test_source_get_proxy_preserves_query_already_in_source_url(monkeypatch):
    monkeypatch.setenv("TEKNEWS_PROXY_URL", "https://proxy.example/edge")
    monkeypatch.setenv("TEKNEWS_PROXY_TOKEN", "unit-test-proxy-token")
    seen = {}

    async def handler(request):
        seen["payload"] = json.loads(request.content)
        return httpx.Response(200, content=b"ok", request=request)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await _source_get(client, "https://www.youtube.com/feeds/videos.xml?channel_id=UC123")

    asyncio.run(run())
    assert seen["payload"]["url"] == "https://www.youtube.com/feeds/videos.xml?channel_id=UC123"


def test_source_get_direct_path_still_supported(monkeypatch):
    monkeypatch.delenv("TEKNEWS_PROXY_URL", raising=False)
    monkeypatch.delenv("TEKNEWS_PROXY_TOKEN", raising=False)
    seen = {}

    async def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"ok": True}, request=request)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            response = await _source_get(client, "https://example.com/feed", {"q": "ai"})
            return response.json()

    assert asyncio.run(run()) == {"ok": True}
    assert seen["url"] == "https://example.com/feed?q=ai"


def test_proxy_url_without_token_fails_closed(monkeypatch):
    monkeypatch.setenv("TEKNEWS_PROXY_URL", "https://proxy.example/edge")
    monkeypatch.delenv("TEKNEWS_PROXY_TOKEN", raising=False)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda request: httpx.Response(200, request=request))) as client:
            await _source_get(client, "https://example.com/feed")

    with pytest.raises(RuntimeError, match="TEKNEWS_PROXY_TOKEN"):
        asyncio.run(run())


def test_backoff_does_not_retry_non_transient_http_status():
    attempts = 0

    async def fail_unauthorized():
        nonlocal attempts
        attempts += 1
        request = httpx.Request("GET", "https://example.com/feed")
        response = httpx.Response(401, request=request)
        response.raise_for_status()

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(_backoff(fail_unauthorized, retries=3))
    assert attempts == 1


def test_safe_exception_does_not_log_api_query_secret():
    request = httpx.Request("GET", "https://newsdata.io/api?apikey=provider-secret")
    response = httpx.Response(401, request=request)
    with pytest.raises(httpx.HTTPStatusError) as caught:
        response.raise_for_status()
    summary = _safe_exception(caught.value)
    assert "newsdata.io" in summary
    assert "provider-secret" not in summary
    assert "apikey" not in summary


def test_supabase_rest_writer_sends_secret_as_apikey_only(monkeypatch):
    from teknews.infra import SupabaseRestWriter

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

    class FakeClient:
        def __init__(self, timeout):
            captured["timeout"] = timeout

        async def request(self, method, url, **kwargs):
            captured["method"] = method
            captured["url"] = url
            captured["headers"] = kwargs["headers"]
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)

    async def run():
        writer = SupabaseRestWriter("https://project.supabase.co", "sb_secret_test")
        await writer._request("GET", "news")

    asyncio.run(run())
    assert captured["method"] == "GET"
    assert captured["headers"]["apikey"] == "sb_secret_test"
    assert "Authorization" not in captured["headers"]
