import asyncio
from types import SimpleNamespace

import httpx

from zhijian import job_analysis as ja
from zhijian import web


def test_click(monkeypatch):
    calls = []
    jid = "2133642860974992655"
    monkeypatch.setenv("ZHIJIAN_ANALYSIS_KEY", "fixture")
    monkeypatch.setattr(web.upwork, "org", lambda uid: uid == 42)
    monkeypatch.setattr(ja, "_cache", {})

    def detail(owner, num):
        return {
            "private": "secret",
            "data": {
                "marketplaceJobPosting": {
                    "id": num,
                    "content": {"description": "full brief" if num == jid else ""},
                }
            },
        }

    monkeypatch.setattr(web.upwork, "detail", detail)
    original = httpx.AsyncClient.post

    async def post(self, url, **kwargs):
        if not url.startswith("https://"):
            return await original(self, url, **kwargs)
        data = kwargs["json"]
        assert data["model"] == "deepseek-flash"
        assert "secret" not in str(data) and "full brief" in str(data)
        calls.append(1)
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": "**分析**<script>"},
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", post)

    async def run():
        base = "http://127.0.0.1:8788"
        path = "/upwork/analyze/"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=web.app),
            base_url=base,
            headers={"Origin": base},
        ) as c:
            assert (await c.post(path + jid)).status_code == 403
            u = SimpleNamespace(id=41)
            monkeypatch.setitem(web.app.dependency_overrides, web.current, lambda: u)
            assert (await c.post(path + jid)).status_code == 403
            u.id = 42
            assert (await c.post(path + jid[:-1] + "6")).status_code == 502
            assert not calls
            for r in await asyncio.gather(
                c.post(path + jid), c.post(path + "02" + jid)
            ):
                assert "<strong>分析</strong>&lt;script&gt;" in r.json()["html"]
            assert (await c.post(path + jid)).status_code == 200
            assert calls == [1]

    asyncio.run(run())
