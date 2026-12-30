"""Single-process owner relay. The Mac initiates all connections."""

import asyncio
import json
import os
import secrets
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

router = APIRouter()
pending = {}
heartbeat = {}
queue = asyncio.Queue(maxsize=6)
folder = Path("evidence/private")


def allowed(uid):
    return str(uid) == os.getenv("ZJ_OWNER")


def snapshot(uid):
    if not allowed(uid):
        raise HTTPException(403)
    try:
        return json.loads((folder / f"{uid}.json").read_text())
    except FileNotFoundError:
        return {"rows": [], "leads": {"jobs": [], "errors": ["等待本机同步"]}}


async def call(uid, action, **params):
    if not allowed(uid):
        raise HTTPException(403)
    if time.monotonic() - heartbeat.get("last", -100) > 50:
        raise HTTPException(503, "Mac 暂未连接，请唤醒本机后重试。")
    if queue.full() or len(pending) >= 6:
        raise HTTPException(429, "请稍后再试")
    key = secrets.token_hex(18)
    future = asyncio.get_running_loop().create_future()
    pending[key] = future
    try:
        await queue.put({"key": key, "action": action, "params": params})
        try:
            result = await asyncio.wait_for(
                future, timeout=290 if action == "analyze" else 65
            )
        except TimeoutError as exc:
            raise HTTPException(504, "本机响应超时，请检查 Mac 网络。") from exc
        if result.get("error"):
            raise HTTPException(502, result["error"])
        return result["data"]
    finally:
        pending.pop(key, None)


@router.post("/private-sync/{action}")
async def sync(action: str, request: Request):
    token = os.getenv("ZJ_SYNC")
    uid = os.getenv("ZJ_OWNER")
    if (
        not token
        or not uid
        or not secrets.compare_digest(
            request.headers.get("authorization", "").encode(),
            ("Bearer " + token).encode(),
        )
    ):
        raise HTTPException(403)
    if action == "snapshot":
        data = await request.json()
        folder.mkdir(mode=0o700, exist_ok=True)
        tmp = folder / f"{uid}.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False))
        tmp.replace(folder / f"{uid}.json")
    elif action == "reply":
        data = await request.json()
        future = pending.get(data["key"])
        if future and not future.done():
            future.set_result(data)
    elif action == "poll":
        heartbeat["last"] = time.monotonic()
        while True:
            try:
                job = await asyncio.wait_for(queue.get(), 22)
            except TimeoutError:
                return {}
            if job["key"] in pending:
                return job
    else:
        raise HTTPException(404)
    return {}
