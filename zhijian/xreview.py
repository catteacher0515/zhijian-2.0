"""Import manually checked public X evidence into a private reader's feed."""

import argparse
import asyncio
import json
import re
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

from .business import enrich
from .money import RULES, TZ, ask, card, deliver, engine


def reviewed(row):
    posts = {}
    name = None
    out = {"title": row["title"]}
    for field in ("sales", "channel", "price"):
        item = row[field]
        match = re.fullmatch(
            r"https://x.com/(\w{1,15})/status/(\d{17,20})", item["url"]
        )
        if not match or (name and name != match[1].lower()):
            raise ValueError("Require one X author")
        name = match[1].lower()
        n = match[2]
        if posts.setdefault(n, item["quote"]) != item["quote"]:
            raise ValueError("Use same excerpt for repeated post")
        out[field] = item
    result = card(name, posts, out)
    if any(
        result["focus"]["proof"][k]["url"].lower() != row[k]["url"].lower()
        for k in RULES
    ):
        raise ValueError("ambiguous evidence")
    return result


async def publish(owner, path):
    rows = [reviewed(row) for row in json.loads(path.read_text())]
    async with engine.begin() as c:
        await c.execute(
            text("INSERT INTO sources(code) VALUES ('xmoney') ON CONFLICT DO NOTHING")
        )
        print("created", await deliver(c, owner, rows, datetime.now(TZ).date()))
    await enrich(owner, ask)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--owner", required=True, type=int)
    args = parser.parse_args()
    asyncio.run(publish(args.owner, args.path))
