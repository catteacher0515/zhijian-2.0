"""Search X with an isolated local Chrome profile. No credentials in the feed."""

import asyncio
import re
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode

from playwright.async_api import Error, async_playwright

PROFILE = Path.home() / "Library/Application Support/Zhijian/X"
READY = PROFILE / "signed-in"
QUERIES = [
    (
        '"first customer" (charged OR subscription OR pricing)',
        "(首单 OR 第一单) (收费 OR 定价)",
    ),
    (
        "(MRR OR revenue) (SEO OR reddit) (subscription OR lifetime)",
        "(收入 OR 营收) (小红书 OR 获客) (订阅 OR 定价)",
    ),
    (
        '("paid me" OR "first sale") ("cold email" OR "cold DM")',
        "(回款 OR 收入) (转介绍 OR 获客) (报价 OR 收费)",
    ),
]


async def browser(p, visible=False):
    PROFILE.mkdir(mode=0o700, parents=True, exist_ok=True)
    return await p.chromium.launch_persistent_context(
        str(PROFILE),
        channel="chrome",
        headless=False,
        args=[] if visible else ["--start-minimized"],
    )


async def login():
    async with async_playwright() as p:
        ctx = await browser(p, True)
        try:
            page = ctx.pages[0]
            await page.goto("https://x.com/", wait_until="domcontentloaded")
            await page.locator('[data-testid="AppTabBar_Home_Link"]').first.wait_for(
                timeout=900000
            )
            READY.touch()
            print("知涧 X 登录完成")
        finally:
            await ctx.close()


async def links(page):
    urls = await page.locator('article[data-testid="tweet"] time').evaluate_all(
        "ts=>ts.map(t=>t.closest('a')?.pathname)"
    )
    return list(
        dict.fromkeys(
            u
            for u in urls
            if u and re.fullmatch(r"/[A-Za-z0-9_]{1,15}/status/[0-9]{15,20}", u)
        )
    )


async def original(page, path):
    tweet = (
        page.locator('article[data-testid="tweet"]')
        .filter(has=page.locator(f'a[href="{path}"] time'))
        .first
    )
    body = tweet.locator('[data-testid="tweetText"]')
    await body.first.wait_for(timeout=8000)
    if (
        await body.count() != 1
        or await tweet.locator('[data-testid="tweet-text-show-more-link"]').count()
    ):
        return
    return (await body.inner_text()).strip()


async def search(now, stats, known):
    if not READY.exists():
        stats["errors"].append("X login required")
        return
    from .money import published

    async with async_playwright() as p:
        ctx = await browser(p)
        try:
            page = await ctx.new_page()
            detail = await ctx.new_page()
            seen = set()
            for term in QUERIES[now.date().toordinal() % len(QUERIES)]:
                q = (
                    term
                    + " -filter:retweets since:"
                    + str(now.date() - timedelta(days=30))
                )
                try:
                    await page.goto(
                        "https://x.com/search?"
                        + urlencode({"q": q, "src": "typed_query"}),
                        wait_until="domcontentloaded",
                    )
                    await page.locator(
                        'article[data-testid="tweet"] time,[data-testid="emptyState"]'
                    ).first.wait_for(timeout=15000)
                    await page.locator(
                        '[data-testid="AppTabBar_Home_Link"]'
                    ).first.wait_for(timeout=5000)
                    paths = await links(page)
                    stats["online"] += 1
                    stats["x_hits"] = stats.get("x_hits", 0) + len(paths)
                except Error:
                    stats["errors"].append("X search unavailable or signed out")
                    continue
                for path in paths[:8]:
                    _, name, _, n = path.split("/")
                    if (
                        n in seen
                        or "https://x.com/i/status/" + n in known
                        or not 0 <= (now - published(n)).days < 30
                    ):
                        continue
                    seen.add(n)
                    try:
                        await detail.goto(
                            "https://x.com" + path,
                            wait_until="domcontentloaded",
                            timeout=15000,
                        )
                        body = await original(detail, path)
                        if body:
                            stats["x_read"] = stats.get("x_read", 0) + 1
                            yield name, {n: body}
                    except Error:
                        stats["errors"].append(n + " unavailable")
        finally:
            await ctx.close()


if __name__ == "__main__":
    asyncio.run(login())
