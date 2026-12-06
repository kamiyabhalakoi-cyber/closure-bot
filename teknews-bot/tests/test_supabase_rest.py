import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from teknews.infra import SupabaseRestWriter


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class _FakeClient:
    def __init__(self):
        self.calls = []

    async def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        params = kwargs.get("params") or {}
        if method == "GET" and url.endswith("/posts"):
            if params.get("select") == "created_at":
                created = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
                return _Response([{"created_at": created}])
            return _Response([{"id": 1}])
        if method == "GET" and url.endswith("/news"):
            col = "uid" if "uid" in params else "url"
            encoded = params[col].removeprefix("in.(").removesuffix(")")
            values = [part.strip('"') for part in encoded.split('","')]
            return _Response([{col: value} for value in values])
        return _Response([])

    async def aclose(self):
        return None


def test_rest_writer_persists_posts_and_checks_existing_rows():
    async def run():
        writer = SupabaseRestWriter("https://example.supabase.co/", "secret")
        fake = _FakeClient()
        writer._client = fake

        age = await writer.last_post_age_minutes()
        assert 4.5 <= age <= 5.5
        assert await writer.title_recent("عنوان آزمایشی", hours=24)

        job = {
            "cluster_id": "c-1",
            "post_title": "عنوان آزمایشی",
            "summary": "خلاصه",
            "lead": {"source_name": "منبع", "url": "https://example.test/news"},
            "score": 0.9,
        }
        await writer.save_post(job, 123)
        method, url, options = fake.calls[-1]
        assert method == "POST" and url.endswith("/posts")
        assert options["json"]["message_id"] == 123
        assert options["json"]["title"] == "عنوان آزمایشی"

        unseen = await writer.filter_unseen_news([
            SimpleNamespace(uid="u1", url="https://example.test/a"),
            SimpleNamespace(uid="u2", url="https://example.test/b"),
        ])
        assert unseen == []
        await writer.close()

    asyncio.run(run())


def test_rest_writer_quotes_in_filter_values():
    value = 'https://example.test/a,"b"'
    filt = SupabaseRestWriter._in_filter([value])
    assert filt.startswith('in.("') and filt.endswith('")')
    assert '\\"b\\"' in filt
