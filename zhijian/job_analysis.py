import asyncio
import json
import os
import re
from pathlib import Path

import httpx
from fastapi import HTTPException

from . import upwork
from .business import md

PROMPT = Path(__file__).with_name("job_prompt.txt").read_text(encoding="utf8")
_pending = {}
_cache = {}


async def generate(owner, jid):
    key = os.getenv("ZHIJIAN_ANALYSIS_KEY")
    if not key:
        raise HTTPException(503, "尚未配置 DeepSeek 密钥。")
    try:
        obj = await asyncio.to_thread(upwork.detail, owner, jid)
        job = obj["data"]["marketplaceJobPosting"]
        content = job.get("content") or {}
        desc = re.sub(
            r"</?untrusted_participant_content>", "", content.get("description") or ""
        ).strip()
        if str(job["id"]) != jid or not desc:
            raise ValueError
        public = {
            "title": content.get("title"),
            "description": desc,
            "contractTerms": job.get("contractTerms"),
        }
    except upwork.SearchError as exc:
        raise HTTPException(502, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, "无法核对任务正文，未调用模型。") from exc
    try:
        async with httpx.AsyncClient(timeout=240) as client:
            r = await client.post(
                "https://api.deepseek.com/chat/completions",
                headers={"Authorization": "Bearer " + key},
                json={
                    "model": "deepseek-flash",
                    "messages": [
                        {"role": "system", "content": PROMPT},
                        {
                            "role": "user",
                            "content": json.dumps(public, ensure_ascii=False),
                        },
                    ],
                },
            )
        if r.status_code == 402:
            raise HTTPException(503, "DeepSeek 余额不足。")
        r.raise_for_status()
        choice = r.json()["choices"][0]
        answer = choice["message"]["content"]
        if choice["finish_reason"] != "stop" or not answer.strip():
            raise ValueError
        return {"html": md.render(answer)}
    except (
        httpx.HTTPError,
        KeyError,
        IndexError,
        AttributeError,
        ValueError,
        TypeError,
    ) as exc:
        raise HTTPException(502, "DeepSeek 未返回完整分析，稍后可重试。") from exc


async def analyze(owner, jid):
    jid = jid.removeprefix("~").removeprefix("02")
    if not re.fullmatch("[1-9][0-9]{14,19}", jid):
        raise HTTPException(400, "无法识别任务编号。")
    k = (owner, jid)
    if k in _cache:
        return _cache[k]
    if k not in _pending:

        async def run():
            try:
                _cache[k] = await generate(owner, jid)
                asyncio.get_running_loop().call_later(3600, _cache.pop, k, None)
                return _cache[k]
            finally:
                _pending.pop(k, None)

        _pending[k] = asyncio.create_task(run())
    return await asyncio.shield(_pending[k])
