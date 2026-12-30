"""Browser search for publicly indexed job leads. Never request Upwork pages."""

import argparse
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parents[1] / "evidence" / "demand"
QUERIES = {
    "办公自动化": "Excel automation",
    "中国市场调研": "China supplier research",
    "文档处理": "PDF Excel",
}
JOB = re.compile(
    r"https://www\.upwork\.com/freelance-jobs/apply/[A-Za-z0-9_-]+~([0-9a-fA-F]{10,32})/?"
)


def read(owner):
    f = BASE / f"leads-{int(owner)}.json"
    if not f.exists():
        return {"jobs": [], "errors": []}
    return json.loads(f.read_text())


def extract(rows):
    for url, label, desc in rows:
        url = url.split("?")[0].split("#")[0]
        m = JOB.fullmatch(url)
        if not m or not label.strip():
            continue
        title = label.strip().splitlines()[-1]
        yield m[1], url, title[:200], desc.removeprefix(label).strip()[:460]


def run(owner):
    from playwright.sync_api import Error, sync_playwright

    now = datetime.now(ZoneInfo("Asia/Taipei"))
    stamp = now.strftime("%Y-%m-%d %H:%M")
    old = read(owner)
    jobs = {j["id"]: j for j in old["jobs"]}
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch(
            channel="chrome", headless=False, args=["--start-minimized"]
        )
        page = b.new_page()
        for group, term in QUERIES.items():
            months = list(
                dict.fromkeys(
                    x.strftime("%B %Y") for x in (now, now - timedelta(days=7))
                )
            )
            for month in months:
                q = f"site:upwork.com/freelance-jobs/apply/ {term} {month}"
                try:
                    r = page.goto(
                        "https://search.yahoo.com/search?" + urlencode({"p": q}),
                        wait_until="domcontentloaded",
                        timeout=18000,
                    )
                    if not r or r.status != 200:
                        errors.append(group + " 搜索不可用")
                        break
                    links = page.locator('a[href*="upwork.com/freelance-jobs/apply/"]')
                    links.first.wait_for(timeout=5000)
                    rows = links.evaluate_all(
                        """ls=>ls.map(a=>[a.href,a.innerText,a.closest('li')?.innerText||''])"""
                    )
                    found = list(extract(rows))
                    if not found:
                        errors.append(group + " 无可解析链接")
                    for key, url, title, desc in found:
                        jobs[key] = {
                            "id": key,
                            "url": url,
                            "title": title,
                            "desc": desc,
                            "group": group,
                            "first": jobs.get(key, {}).get("first", stamp),
                        }
                except Error:
                    errors.append(group + " 无匹配或页面超时")
        b.close()
    data = {
        "checked": stamp,
        "errors": errors,
        "jobs": sorted(jobs.values(), key=lambda j: j["first"], reverse=True)[:150],
    }
    BASE.mkdir(parents=True, exist_ok=True)
    path = BASE / f"leads-{owner}.json"
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    tmp.replace(path)
    print(stamp, len(data["jobs"]), errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--owner", type=int, required=True)
    run(parser.parse_args().owner)
