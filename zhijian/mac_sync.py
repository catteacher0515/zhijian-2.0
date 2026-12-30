import asyncio
from pathlib import Path

import httpx
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy.exc import SQLAlchemyError

from . import job_analysis, upwork, web

OWNER = 4


async def main():
    token = (
        (Path.home() / "Library/Application Support/Zhijian/sync.key")
        .read_text()
        .strip()
    )
    async with httpx.AsyncClient(
        base_url="https://zhijianhub.cn/private-sync/",
        headers={"Authorization": "Bearer " + token, "Origin": "https://zhijianhub.cn"},
        timeout=40,
    ) as client:

        async def send(action, data):
            r = await client.post(action, json=data)
            r.raise_for_status()
            return r.json()

        async def snapshots():
            last = None
            while True:
                try:
                    rows = []
                    before = 0
                    async with web.engine.connect() as c:
                        while True:
                            part, before = await web.page_data(
                                c, "focus", "", before, None, OWNER, "money"
                            )
                            rows.extend(dict(r) for r in part if r.owner_id == OWNER)
                            if not before:
                                break
                    data = jsonable_encoder(
                        {"rows": rows, "leads": web.read_leads(OWNER)}
                    )
                    if data != last:
                        await send("snapshot", data)
                        print(
                            "synced", len(rows), len(data["leads"]["jobs"]), flush=True
                        )
                        last = data
                except (
                    SQLAlchemyError,
                    OSError,
                    httpx.HTTPError,
                    ValueError,
                    TypeError,
                ) as e:
                    print("snapshot", type(e).__name__, flush=True)
                await asyncio.sleep(120)

        async def execute(job):
            p = job["params"]
            reply = {"key": job["key"]}
            try:
                if job["action"] == "search":
                    jobs = await asyncio.to_thread(
                        upwork.search, OWNER, p["term"], p["mode"]
                    )
                    reply["data"] = [upwork.display(j) for j in jobs]
                elif job["action"] == "analyze":
                    reply["data"] = await job_analysis.analyze(OWNER, p["jid"])
                else:
                    return
            except upwork.SearchError as e:
                reply["error"] = str(e)
            except HTTPException as e:
                reply["error"] = str(e.detail)
            except (OSError, httpx.HTTPError, ValueError, KeyError, TypeError):
                reply["error"] = "本机执行失败，请检查授权。"
            try:
                await send("reply", reply)
            except httpx.HTTPError:
                print("reply failed", flush=True)

        async with asyncio.TaskGroup() as group:
            group.create_task(snapshots())
            while True:
                try:
                    job = await send("poll", {})
                    if job:
                        group.create_task(execute(job))
                except (OSError, httpx.HTTPError, ValueError, KeyError, TypeError):
                    await asyncio.sleep(10)


if __name__ == "__main__":
    asyncio.run(main())
