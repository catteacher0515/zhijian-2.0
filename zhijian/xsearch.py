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


# Rotate single-author searches so popular accounts cannot crowd out smaller ones.
WATCH = (
    "kongge_space",
    "Mileson07",
    "axichuhai",
    "JiangK82705",
    "xionghuanwei",
    "xiaomanhedy",
)
SIGNALS = "(收入 OR 首单 OR 营收 OR 订单 OR 获客 OR 付费 OR 成交 OR 回款 OR 定价 OR 接单 OR 收款 OR 复盘 OR 佣金 OR 赚了 OR 带货 OR 分成 OR 广告费 OR 商单 OR 转化)"


def plan(day):
    start = day.toordinal() * 2
    for offset in range(min(2, len(WATCH))):
        author = WATCH[(start + offset) % len(WATCH)]
        yield author, f"from:{author} {SIGNALS}"
    for term in QUERIES[day.toordinal() % len(QUERIES)]:
        yield None, term


async def browser(p, visible=False):
    PROFILE.mkdir(mode=0o700, parents=True, exist_ok=True)
    return await p.chromium.launch_persistent_context(
        str(PROFILE),
        channel="chrome",
        ignore_default_args=["--use-mock-keychain", "--password-store=basic"],
        headless=False,
        args=[] if visible else ["--start-minimized"],
    )


async def login():
    PROFILE.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (PROFILE / "SingletonLock").is_symlink():
        raise SystemExit("请先退出知涧专用 Chrome，再重新打开登录入口。")
    print(
        "在专用 Chrome 登录 X。看到首页后，在该窗口按 ⌘Q 退出专用 Chrome，知涧会检查登录状态。",
        flush=True,
    )
    proc = await asyncio.create_subprocess_exec(
        "/usr/bin/open",
        "-n",
        "-W",
        "-a",
        "Google Chrome",
        "--args",
        f"--user-data-dir={PROFILE}",
        "--no-first-run",
        "--no-default-browser-check",
        "https://x.com/",
    )
    if await proc.wait():
        raise SystemExit("未能打开 Chrome")
    async with async_playwright() as p:
        ctx = await browser(p)
        try:
            page = ctx.pages[0]
            await page.goto("https://x.com/", wait_until="domcontentloaded")
            await page.locator('[data-testid="AppTabBar_Home_Link"]').first.wait_for(
                timeout=20000
            )
            READY.touch()
            print("知涧 X 登录完成")
        except Error:
            READY.unlink(missing_ok=True)
            raise SystemExit(
                "未确认 X 登录，请检查网络和专用窗口的登录状态。"
            ) from None
        finally:
            await ctx.close()


async def links(page):
    urls = await page.locator('article[data-testid="tweet"] time').evaluate_all(
        "ts=>ts.map(t=>t.closest('a')?.pathname)"
    )
    return list(
        dict.fromkeys(
            u
            for u in (path.removesuffix("/history") for path in urls if path)
            if u and re.fullmatch(r"/[A-Za-z0-9_]{1,15}/status/[0-9]{15,20}", u)
        )
    )


async def original(page, path):
    tweet = (
        page.locator('article[data-testid="tweet"]')
        .filter(
            has=page.locator(f'a[href="{path}"] time, a[href="{path}/history"] time')
        )
        .first
    )
    body = tweet.locator('[data-testid="tweetText"]')
    rich = tweet.locator('[data-testid="twitterArticleRichTextView"]').first
    await tweet.locator(
        '[data-testid="twitterArticleRichTextView"], [data-testid="tweetText"]'
    ).first.wait_for(timeout=12000)
    if await tweet.locator('[data-testid="twitterArticleReadView"]').count():
        await rich.wait_for(timeout=10000)
        title = await tweet.locator(
            '[data-testid="twitter-article-title"]'
        ).first.inner_text()
        content = await rich.evaluate("""node => {
            const copy = node.cloneNode(true);
            copy.querySelectorAll('article, [data-testid="tweet"], [data-testid="tweetText"], [data-testid="card.wrapper"], [role="article"]').forEach(el => el.remove());
            copy.querySelectorAll('br').forEach(el => el.replaceWith('\\n'));
            copy.querySelectorAll('div,p,li,h1,h2,h3,blockquote').forEach(el => el.append('\\n'));
            return copy.textContent.replace(/\\n+/g,'\\n').trim()
        }""")
        if content:
            return title.strip() + "\n" + content
        return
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
            for author, term in plan(now.date()):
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
                    if author:
                        paths = [
                            path
                            for path in paths
                            if path.split("/")[1].lower() == author.lower()
                        ]
                        stats.setdefault("watched", {})[author] = len(paths)
                    stats["online"] += 1
                    stats["x_hits"] = stats.get("x_hits", 0) + len(paths)
                except Error:
                    stats["errors"].append("X search unavailable or signed out")
                    continue
                for path in paths[: 4 if author else 8]:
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
                        else:
                            stats["errors"].append(n + " ambiguous or truncated")
                    except Error as exc:
                        stats["errors"].append(n + " " + type(exc).__name__)
        finally:
            await ctx.close()


if __name__ == "__main__":
    asyncio.run(login())
