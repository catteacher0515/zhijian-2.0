import asyncio
import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from zhijian import db, money, web, worker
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
            for module in (db, web, worker):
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
        for path in ["/", "/?topic=x", "/?topic=maker", "/?topic=money"]:
            page = (await reader.get(path)).text
            assert "拿到首单" in page and "Corrected version" not in page
            assert 'href="https://x.com/test/status/123"' in page
        assert "拿到首单" not in (await reader.get("/?topic=tool")).text

        async with engine.begin() as c:
            await c.execute(text("INSERT INTO sources(code) VALUES ('hn')"))
            owner = await c.scalar(text("SELECT id FROM users WHERE name='other'"))
            day = await c.scalar(
                text("SELECT (now() AT TIME ZONE 'Asia/Taipei')::date")
            )
            items = [
                dict(
                    first[0],
                    title=f"案例独占{i}",
                    key=f"hn-{i}",
                    url=f"https://news.ycombinator.com/item?id={i}",
                )
                for i in range(4)
            ]
            assert await money.deliver(c, owner, items, day) == 3
            assert await money.deliver(c, owner, items, day) == 0
            rows, _ = await web.page_data(c, "focus", "", 0, None, owner, "money")
            private = [r for r in rows if r.owner_id == owner]
            assert len(private) == 3
            target = private[0]
        for path in [
            "/",
            "/?topic=money",
            "/?view=feed",
            "/?view=review",
            "/?source=hn",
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


def test_money_offline(monkeypatch, tmp_path):
    monkeypatch.setattr(money, "BASE", tmp_path)
    now = money.datetime.now(money.TZ)
    row = {
        "id": "44",
        "author": "author",
        "date": now.isoformat(),
        "url": "https://news.ycombinator.com/item?id=44",
        "body": "My first customer paid for custom bread.",
    }
    out = {
        "ok": True,
        "checked": True,
        "quote": "My first customer paid",
        "title": "按需制作面包",
        "summary": "作者出售定制面包。",
        "note": "配送的成本是多少？",
    }
    with pytest.raises(ValueError):
        money.validate({**out, "summary": "作者收入900美元"}, row)
    with pytest.raises(ValueError):
        money.validate({**out, "quote": "fabricated evidence"}, row)
    with pytest.raises(ValueError, match="bundle price"):
        money.validate(
            {**out, "summary": "每个模板收费9美元"},
            {**row, "body": "My first customer paid $9 for a pack of 30 templates."},
        )
    path = money.cache_path(row)
    path.parent.mkdir()
    path.write_text(money.json.dumps(out))

    async def run():
        def unavailable(request):
            raise httpx.ConnectError("offline")

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(unavailable)
        ) as client:
            cards, calls, ok = await money.choose(
                client, [{**row, "id": "45", "score": 9}, {**row, "score": 2}], 3, now
            )
            assert len(cards) == 1 and calls == 1 and not ok

    asyncio.run(run())


def test_money_review():
    row = {"body": "I sell handmade hats to my customers at the weekly market."}
    draft = {
        "ok": True,
        "title": "手工帽子生意",
        "summary": "作者在集市出售手工帽子。",
        "quote": "I sell handmade hats",
        "note": "摊位租金是多少？",
    }

    async def check():
        for accepted in (True, False):
            replies = iter([draft, {"pass": accepted}])

            def respond(request, answers=replies):
                return httpx.Response(
                    200, json={"message": {"content": money.json.dumps(next(answers))}}
                )

            async with httpx.AsyncClient(
                transport=httpx.MockTransport(respond)
            ) as client:
                assert bool(await money.summarize(client, row)) == accepted

    asyncio.run(check())
