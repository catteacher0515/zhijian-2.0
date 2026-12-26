import asyncio
import fcntl
import json
import os
import time
from pathlib import Path

import httpx
from sqlalchemy import text

from .db import ROOT, engine

PROMPT = Path(__file__).with_name("analysis_prompt.txt").read_text()
MODEL = "deepseek-v4-pro"
CACHE = ROOT / "evidence" / "dsauto"
VERSION = "ds1300-v1"


async def produce(client, source, title, materials):
    req = {
        "model": MODEL,
        "messages": [
            {
                "role": "system",
                "content": PROMPT.replace(
                    "公开推文", "公开评论" if source == "hn" else "公开推文"
                )
                + "\n使用 Markdown 二级标题分隔信息卡、七问、个人启发。资料不足时缩短，明确未知，不补写事实。",
            },
            {
                "role": "user",
                "content": title + "\n" + json.dumps(materials, ensure_ascii=False),
            },
        ],
    }
    t = time.monotonic()
    res = await client.post(
        "https://api.deepseek.com/chat/completions",
        headers={"Authorization": "Bearer " + os.environ["ZHIJIAN_ANALYSIS_KEY"]},
        json=req,
        timeout=600,
    )
    if res.status_code == 402:
        req["max_tokens"] = 8192
        res = await client.post(
            "https://api.deepseek.com/chat/completions",
            headers={"Authorization": "Bearer " + os.environ["ZHIJIAN_ANALYSIS_KEY"]},
            json=req,
            timeout=600,
        )
    res.raise_for_status()
    obj = res.json()
    choice = obj["choices"][0]
    body = choice["message"]["content"]
    if choice["finish_reason"] != "stop" or not body.strip():
        raise ValueError("incomplete")
    return {
        "markdown": body,
        "version": VERSION,
        "model": obj["model"],
        "elapsed": time.monotonic() - t,
        "usage": obj["usage"],
    }


async def save(owner, rid, note):
    async with engine.begin() as c:
        await c.execute(
            text("""INSERT INTO money_notes(owner_id,revision_id,notes)
        SELECT :owner,:rid,cast(:note as jsonb) FROM publications
        WHERE (owner_id=:owner OR owner_id IS NULL) AND revision_id=:rid
        ON CONFLICT(owner_id,revision_id) DO UPDATE SET notes=excluded.notes,created_at=now()
        WHERE money_notes.notes->>'version' IS DISTINCT FROM :version"""),
            {"owner": owner, "rid": rid, "note": json.dumps(note), "version": VERSION},
        )


async def process(client, owner, row, materials):
    rid = row.revision_id
    folder = CACHE / str(owner)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = folder / f"{rid}-{VERSION}.json"
    with target.with_suffix(".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        await cached(client, owner, row, materials, target)


async def cached(client, owner, row, materials, target):
    rid = row.revision_id
    folder = target.parent
    if target.exists():
        note = json.loads(target.read_text())
    else:
        (folder / f"{rid}.input.json").write_text(
            json.dumps(materials, ensure_ascii=False)
        )
        note = await produce(client, row.source, row.title, materials)
        tmp = target.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(note, ensure_ascii=False))
        tmp.replace(target)
    await save(owner, rid, note)
    print(rid, len(note["markdown"]), flush=True)


async def enrich(owner):
    if not os.getenv("ZHIJIAN_ANALYSIS_KEY"):
        print("analysis disabled: missing key")
        return
    async with engine.connect() as c:
        rows = (
            await c.execute(
                text("""SELECT p.revision_id,a.source,a.original_url,r.title,r.focus
        FROM publications p JOIN revisions r ON r.id=p.revision_id
        JOIN articles a ON a.id=p.article_id
        LEFT JOIN money_notes m ON m.owner_id=:owner AND m.revision_id=p.revision_id
        WHERE (p.owner_id=:owner OR p.owner_id IS NULL) AND a.source IN ('xmoney','hn') AND m.notes->>'version' IS DISTINCT FROM :version
        ORDER BY (a.source='xmoney') DESC,p.visible_at LIMIT 10"""),
                {"owner": owner, "version": VERSION},
            )
        ).all()
    async with httpx.AsyncClient() as client:
        for row in rows:
            try:
                if row.source == "hn":
                    path = CACHE / str(owner) / f"{row.revision_id}.input.json"
                    if not path.exists():
                        continue
                    materials = json.loads(path.read_text())
                    if row.original_url not in materials:
                        continue
                else:
                    materials = {
                        v["url"]: v["quote"] for v in row.focus["proof"].values()
                    }
                await process(client, owner, row, materials)
            except (
                httpx.HTTPError,
                ValueError,
                KeyError,
                TypeError,
                IndexError,
                AttributeError,
                OSError,
            ) as e:
                if (
                    isinstance(e, httpx.HTTPStatusError)
                    and e.response.status_code == 402
                ):
                    print(
                        "analysis deferred: insufficient balance",
                        row.revision_id,
                        flush=True,
                    )
                    break
                print(
                    "analysis deferred", row.revision_id, type(e).__name__, flush=True
                )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--owner", type=int, required=True)
    asyncio.run(enrich(parser.parse_args().owner))
