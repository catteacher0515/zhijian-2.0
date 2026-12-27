import asyncio
import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from zhijian import business, db, deep_analysis, money, web, worker
from zhijian.editor import publish
from zhijian.feeds import canonical, download, parse


def test_canonical():
    assert (
        canonical("https://example.org/v/?utm_source=a&lang=zh#fragment")
        == "https://example.org/v?lang=zh"
    )
    assert canonical("https://example.org/v?edition=1") != canonical(
        "https://example.org/v?edition=2"
    )
    with pytest.raises(ValueError):
        canonical("javascript:alert(1)")


def test_retry():
    attempts = []

    def request(req):
        attempts.append(req)
        return httpx.Response(503 if len(attempts) == 1 else 200, content=b"feed")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            data, _ = await download(client, "https://example.org/", {})
            assert data == b"feed" and len(attempts) == 2

    asyncio.run(run())


def test_postgres(monkeypatch, tmp_path):
    monkeypatch.setattr(worker, "ROOT", tmp_path)

    async def run():
        root = db.engine
        schema = "test_" + uuid.uuid4().hex
        async with root.begin() as c:
            await c.execute(text(f"CREATE SCHEMA {schema}"))
        isolated = create_async_engine(
            root.url, connect_args={"server_settings": {"search_path": schema}}
        )
        try:
            for module in (db, web, worker, deep_analysis):
                monkeypatch.setattr(module, "engine", isolated)
            await db.init()
            await check(isolated, monkeypatch)
        finally:
            await isolated.dispose()
            async with root.begin() as c:
                await c.execute(text(f"DROP SCHEMA {schema} CASCADE"))
            await root.dispose()

    asyncio.run(run())


async def check(engine, monkeypatch):
    xml = b'<rss version="2.0"><channel><item><title>First</title><link>https://blog.github.com/a</link></item></channel></rss>'
    sample = Path("evidence/first/github.xml")
    rows, _ = parse(sample.read_bytes() if sample.exists() else xml, "github", False)
    async with engine.begin() as c:
        await c.execute(text("INSERT INTO sources(code) VALUES('github')"))

    async def write():
        async with engine.begin() as c:
            return await worker.ingest(c, "github", rows, True)

    with pytest.raises(RuntimeError):
        async with engine.begin() as c:
            await worker.ingest(c, "github", rows, True)
            raise RuntimeError("interrupted before commit")
    async with engine.connect() as c:
        assert not await c.scalar(text("SELECT count(*) FROM articles"))
    res = await asyncio.gather(write(), write())
    print("concurrent", res)
    assert sorted(x["created"] for x in res) == [0, len(rows)]
    assert (await write()) == {"created": 0, "revised": 0}
    async with engine.begin() as c:
        ids = (await c.execute(text("SELECT id FROM revisions"))).scalars().all()
        assert len(ids) == len(rows)
        assert await publish(c, ids, "admin") == len(rows)
        assert await publish(c, ids, "admin") == 0
        changed = [dict(rows[0], title="Corrected version", hash="v2")]
        assert (await worker.ingest(c, "github", changed, False))["revised"] == 1
        public, _ = await web.page_data(c, "feed", "", 0, None)
        assert len(public) == len(rows) and "Corrected version" not in {
            a.title for a in public
        }

    async def broken(req):
        return httpx.Response(200, content=b"<rss>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(broken)) as client:
        await worker.collect(client, "github", True)
    async with engine.connect() as c:
        assert (
            await c.scalar(text("SELECT failures FROM sources WHERE code='github'"))
            == 1
        )
        assert not await c.scalar(
            text("SELECT last_ok FROM sources WHERE code='github'")
        )
    base = "http://127.0.0.1:8788"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=web.app),
        base_url=base,
        headers={"Origin": base},
    ) as reader:
        form = {
            "name": "local",
            "password": uuid.uuid4().hex,
            "mode": "register",
            "is_admin": "true",
        }
        assert (await reader.post("/account", data=form)).status_code == 303
        assert (
            await reader.post("/admin/publish", data={"revisions": ids})
        ).status_code == 403

        async def offline(*args, **kwargs):
            raise AssertionError("outbound HTTP on reading path")

        monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", offline)
        page = await reader.get("/?view=feed")
        assert page.status_code == 200 and rows[0]["title"] in page.text
        async with engine.begin() as c:
            await c.execute(text("UPDATE users SET is_admin=true WHERE name='local'"))
        assert "Corrected version" in (await reader.get("/?view=review")).text
        async with engine.connect() as c:
            rid = await c.scalar(text("SELECT max(id) FROM revisions"))
        assert (
            await reader.post("/admin/publish", data={"revisions": rid})
        ).status_code == 303
        assert "Corrected version" in (await reader.get("/?view=feed")).text
        async with engine.connect() as c:
            aid = await c.scalar(
                text("SELECT article_id FROM revisions WHERE id=:r"), {"r": rid}
            )
        path = f"/me/feedback/{aid}"
        vote = {"revision": rid, "verdict": "worth"}
        pressed = 'value="worth" aria-pressed="true"'
        assert (
            await reader.post(path, data={**vote, "revision": 0})
        ).status_code == 409
        for _ in range(2):
            assert (await reader.post(path, data=vote)).status_code == 200
        assert pressed in (await reader.get("/?view=feed")).text
        cookies = httpx.Cookies(reader.cookies)
        reader.cookies.clear()
        assert (await reader.post(path, data=vote)).status_code == 401
        assert (
            await reader.post("/account", data={**form, "name": "other"})
        ).status_code == 303
        assert pressed not in (await reader.get("/?view=feed")).text
        assert (
            await reader.post(path, data={**vote, "owner_id": 1, "verdict": "skip"})
        ).status_code == 200
        reader.cookies = cookies
        assert pressed in (await reader.get("/?view=feed")).text
        assert (
            await reader.post(path, data={**vote, "verdict": "clear"})
        ).status_code == 200
        assert pressed not in (await reader.get("/?view=feed")).text
        async with engine.begin() as c:
            await c.execute(
                text(
                    "INSERT INTO chinese_editions VALUES (:rid,'中文标题','中文摘要')"
                ),
                {"rid": rid},
            )
        translated = (await reader.get("/?view=feed")).text
        assert "中文标题</a>" in translated and "<p>中文摘要</p>" in translated
        assert '<p lang="en">Corrected version</p>' in translated
        async with engine.begin() as c:
            await c.execute(text("INSERT INTO sources(code) VALUES('hot'),('stream')"))
            first, _ = parse(hot_sample("普通人用 AI 做出作品，拿到首单"), "hot", False)
            assert (await worker.ingest(c, "hot", first, True))["created"] == 1
            assert (await worker.ingest(c, "stream", first, True))["created"] == 0
            new_id = await c.scalar(text("SELECT max(id) FROM revisions"))
        assert "拿到首单" not in (await reader.get("/")).text
        async with engine.begin() as c:
            await publish(c, [new_id], "admin")
        for path in ["/", "/?topic=x", "/?topic=maker"]:
            page = (await reader.get(path)).text
            assert "拿到首单" in page and "Corrected version" not in page
            assert 'href="https://x.com/test/status/123"' in page
        assert "拿到首单" not in (await reader.get("/?topic=money")).text
        assert "拿到首单" not in (await reader.get("/?topic=tool")).text

        async with engine.begin() as c:
            await c.execute(text("INSERT INTO sources(code) VALUES ('xmoney')"))
            owner = await c.scalar(text("SELECT id FROM users WHERE name='other'"))
            day = await c.scalar(
                text("SELECT (now() AT TIME ZONE 'Asia/Taipei')::date")
            )
            items = [
                dict(
                    first[0],
                    title=f"案例独占{i}",
                    key=f"hn-{i}",
                    url=f"https://x.com/test/status/{i}",
                    focus={
                        "topic": "money",
                        "handle": "test",
                        "proof": {
                            k: {
                                "text": "示例",
                                "quote": "sale",
                                "url": "https://x.com/test/status/1",
                            }
                            for k in money.RULES
                        },
                    },
                )
                for i in range(4)
            ]
            assert await money.deliver(c, owner, items, day) == 3
            assert await money.deliver(c, owner, items, day) == 0
            rows, _ = await web.page_data(c, "focus", "", 0, None, owner, "money")
            private = [r for r in rows if r.owner_id == owner]
            assert len(private) == 3
            target = private[0]

        async def offline(*args):
            raise httpx.ConnectError("offline")

        monkeypatch.setenv("ZHIJIAN_ANALYSIS_KEY", "test")
        monkeypatch.setattr(deep_analysis, "CACHE", worker.ROOT)
        monkeypatch.setattr(deep_analysis, "produce", offline)
        await deep_analysis.enrich(owner)
        async with engine.connect() as c:
            rows, _ = await web.page_data(c, "focus", "", 0, None, owner, "money")
            assert len(rows) == 3 and not any(r.notes for r in rows)
        calls = []

        async def model(client, source, title, materials):
            calls.append(title)
            return {
                "version": deep_analysis.VERSION,
                "markdown": "## 七问\n收入 $99\n## 个人启发\n私人建议",
            }

        monkeypatch.setattr(deep_analysis, "produce", model)
        await deep_analysis.enrich(owner)
        await deep_analysis.enrich(owner)
        assert len(calls) == 3
        async with engine.connect() as c:
            rows, _ = await web.page_data(c, "focus", "", 0, None, owner, "money")
            assert all("私人建议" in r.notes["markdown"] for r in rows)
            others, _ = await web.page_data(c, "feed", "", 0, None, owner + 1)
            assert not any(r.notes for r in others)
        for path in [
            "/",
            "/?topic=money",
            "/?view=feed",
            "/?view=review",
            "/?source=xmoney",
        ]:
            assert "案例独占" not in (await reader.get(path)).text
        assert (
            await reader.post(
                f"/me/feedback/{target.article_id}",
                data={"revision": target.revision_id, "verdict": "worth"},
            )
        ).status_code == 409


def hot_sample(title):
    return f"""<rss version="2.0"><channel><item><title>{title}</title>
    <link>https://aihot.news/items/demo</link>
    <description><![CDATA[<p>中文摘要</p><p>🔗 <a href="https://x.com/test/status/123?s=20">阅读原文</a></p>]]></description>
    </item></channel></rss>""".encode()


def test_topic_filter():
    for title in ["创业公司融资并推出工具", "高管离职", "今年行业报告上线"]:
        assert parse(hot_sample(title), "stream", False) == ([], 0)
    for title, topic in [
        ("周末摆摊如何拿到首单", "money"),
        ("语音助手上线", "tool"),
        ("短片制作教程", "play"),
    ]:
        rows, _ = parse(hot_sample(title), "hot", False)
        assert rows[0]["focus"]["topic"] == topic
        assert rows[0]["excerpt"] == "中文摘要"


def test_x_proof():
    n = "1265176881982308353"
    name, posts = money.thread(
        f'<div data-screenname="demo" data-tweet="{n}">$2063 revenue</div><div data-screenname="demo" data-tweet="2">Twitter drove 25% of traffic</div><div data-screenname="demo" data-tweet="3">lifetime plan</div><div data-screenname="other" data-tweet="4">charged $99</div>',
        n,
    )
    out = {
        "title": "首发复盘",
        "channel": {"text": "推特带来25%流量", "quote": posts["2"]},
        "price": {"text": "终身方案", "quote": posts["3"]},
        "sales": {"text": "营收2063美元", "quote": posts[n]},
    }
    assert money.card(name, posts, out)["focus"]["proof"]["channel"]["url"].endswith(
        "/demo/status/2"
    )
    with pytest.raises(ValueError, match="unsupported conversion"):
        money.card(
            name,
            {**posts, n: "$2063 revenue 53 members"},
            {
                **out,
                "sales": {
                    "text": "53名付费用户，收入2063美元",
                    "quote": "$2063 revenue 53 members",
                },
            },
        )
    for q in ("charged $99", "my first customer", ""):
        with pytest.raises(ValueError):
            money.card(
                name, posts, {**out, "price": {"quote": q, "text": "一次性收费"}}
            )

    async def check():
        async with httpx.AsyncClient() as client:
            assert not await money.select(
                client,
                name,
                {n: "My first customer collected 59 videos for her moms 74th birthday"},
            )

    asyncio.run(check())


@pytest.mark.parametrize("approved", [True, False])
def test_money_review(approved, monkeypatch):
    monkeypatch.setenv("ZHIJIAN_DEEPSEEK_API_KEY", "mock")
    posts = {
        "1265176881982308353": "$2063 revenue",
        "2": "Twitter drove 25% of traffic",
        "3": "lifetime plan",
    }
    answers = iter(
        [
            {
                "title": "首发复盘",
                "channel": {"text": "推特带来25%流量", "index": 2},
                "price": {"text": "终身方案", "index": 3},
                "sales": {"text": "营收2063美元", "index": 1},
            },
            {"pass": approved},
        ]
    )

    def mock(request):
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": money.json.dumps(next(answers))},
                    }
                ]
            },
        )

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as c:
            assert bool(await money.select(c, "demo", posts)) == approved

    asyncio.run(check())


def test_x_review_links():
    from zhijian.xreview import reviewed

    proof = {
        "url": "https://x.com/demo/status/2133264023453831368",
        "quote": "Our first sale came from X, $99 lifetime",
    }
    row = {
        "title": "首单",
        "channel": {**proof, "text": "来自推特"},
        "price": {**proof, "text": "终身版99美元"},
        "sales": {**proof, "text": "首单99美元"},
    }
    assert reviewed(row)["url"] == proof["url"]
    row["price"]["url"] = proof["url"].replace("/demo/", "/another/")
    with pytest.raises(ValueError, match="one X author"):
        reviewed(row)


def test_deep_sections():
    main, private = business.sections(
        "## 信息卡\n<script>alert()</script>\n![t](https://example.com/image)\n## 个人启发\n独立建议"
    )
    assert "<script>" not in main and "<img" not in main
    assert "独立建议" not in main and "独立建议" in private


def test_deepseek_original(monkeypatch):
    monkeypatch.setenv("ZHIJIAN_ANALYSIS_KEY", "dummy")
    original = "## 七问\n" + "成本和收入 $99。" * 200 + "\n## 个人启发\n原样保留"

    def reply(request):
        body = money.json.loads(request.content)
        assert body["model"] == "deepseek-flash"
        assert "1300" in body["messages"][0]["content"]
        assert "max_tokens" not in body
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "usage": {},
                "choices": [
                    {"finish_reason": "stop", "message": {"content": original}}
                ],
            },
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            result = await deep_analysis.produce(
                client, "xmoney", "案例", {"url": "原文"}
            )
            assert result["markdown"] == original

    asyncio.run(run())


def test_watch_rotation():
    from datetime import date, timedelta

    from zhijian.xsearch import WATCH, plan

    seen = set()
    assert len(set(WATCH)) == len(WATCH)
    for n in range((len(WATCH) + 1) // 2):
        jobs = list(plan(date(2026, 12, 26) + timedelta(days=n)))
        assert sum(a is None for a, _ in jobs) == 2
        for a, q in jobs:
            if a:
                assert q.startswith(f"from:{a} ")
                seen.add(a)
    assert seen == set(WATCH)


def test_demand_scope(tmp_path, monkeypatch):
    from zhijian import demand

    monkeypatch.setattr(demand, "BASE", tmp_path)
    url = "https://www.upwork.com/freelance-jobs/apply/Excel_~022133249624120949033/"
    assert list(
        demand.extract(
            [
                (url + "?q=foo", "Upwork\nExcel", "Upwork\nExcel\nMerge"),
                ("https://example.org/" + url, "Bad", "x"),
            ]
        )
    ) == [("022133249624120949033", url, "Excel", "Merge")]
    (tmp_path / "leads-4.json").write_text('{"jobs":[1]}')
    assert demand.read(4)["jobs"] == [1] and not demand.read(5)["jobs"]


def test_upwork_owner_refresh_and_readonly(tmp_path, monkeypatch):
    import json

    from zhijian import upwork

    monkeypatch.setattr(upwork, "HOME", tmp_path)
    for name, value in [
        ("owner", {"owner": 7, "org_uid": "sample"}),
        ("client", {"client_id": "demo"}),
        (
            "token",
            {
                "access_token": "expired",
                "issued": 1,
                "expires_in": 1,
                "refresh_token": "old",
            },
        ),
    ]:
        (tmp_path / f"{name}.json").write_text(json.dumps(value))
    with pytest.raises(PermissionError):
        upwork.search(8, "test", "title")
    with pytest.raises(upwork.SearchError):
        upwork.search(7, "one two three four", "title")

    def handler(req):
        if str(req.url) == upwork.TOKEN:
            return httpx.Response(
                200,
                json={
                    "access_token": "fresh",
                    "expires_in": 3600,
                    "refresh_token": "new",
                },
            )
        assert str(req.url) == upwork.SERVER
        assert req.headers["authorization"] == "Bearer fresh"
        obj = json.loads(req.content)
        if obj["method"] == "initialize":
            return httpx.Response(
                200, json={"id": 1, "result": {"protocolVersion": "2025-06-18"}}
            )
        if obj["method"] == "notifications/initialized":
            return httpx.Response(202)
        assert obj["params"]["name"] == "upwork__find_jobs"
        assert obj["params"]["arguments"]["action"] == "search"
        assert obj["params"]["arguments"]["params"]["title"] == "Excel"
        return httpx.Response(
            200, json={"id": 2, "result": {"content": [{"text": '{"jobs":[]}'}]}}
        )

    monkeypatch.setattr(
        httpx, "HTTPTransport", lambda **kwargs: httpx.MockTransport(handler)
    )
    assert upwork.search(7, "Excel", "title") == []
    assert upwork.config("token.json")["refresh_token"] == "new"
    with pytest.raises(ValueError):
        upwork.display({"url": "https://www.upwork.com.example/jobs/1"})
