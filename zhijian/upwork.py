"""User-initiated, read-only Upwork MCP requests. No persistent job cache."""

import json
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx

HOME = Path.home() / "Library/Application Support/Zhijian/Upwork"
SERVER = "https://mcp.upwork.com/mcp"
TOKEN = "https://www.upwork.com/api/v3/oauth2/token"
LOCK = threading.Lock()
AUTH = "Upwork 需要重新授权，请在本机重新连接。"


class SearchError(Exception):
    pass


def config(name):
    return json.loads((HOME / name).read_text())


def org(owner):
    try:
        binding = config("owner.json")
        if owner and owner == binding["owner"]:
            return binding["org_uid"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def access(client, force=False):
    old = config("token.json")
    if not force and old["issued"] + int(old["expires_in"]) > time.time() + 120:
        return old["access_token"]
    if not old.get("refresh_token"):
        raise SearchError(AUTH)
    r = client.post(
        TOKEN,
        data={
            "client_id": config("client.json")["client_id"],
            "grant_type": "refresh_token",
            "refresh_token": old["refresh_token"],
            "resource": SERVER,
        },
    )
    if r.status_code in (400, 401):
        raise SearchError(AUTH)
    r.raise_for_status()
    new = r.json()
    if not new.get("access_token"):
        raise SearchError(AUTH)
    new.setdefault("refresh_token", old["refresh_token"])
    new["issued"] = int(time.time())
    with tempfile.NamedTemporaryFile(dir=HOME, mode="w", delete=False) as f:
        json.dump(new, f)
    Path(f.name).replace(HOME / "token.json")
    return new["access_token"]


def search_once(client, token, uid, params, action="search"):
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-06-18",
    }

    def rpc(method, args, i=None):
        data = {"jsonrpc": "2.0", "method": method, "params": args}
        if i:
            data["id"] = i
        r = client.post(SERVER, headers=headers, json=data)
        if r.status_code == 429:
            raise SearchError("Upwork 搜索已到限额，请稍后再试。")
        r.raise_for_status()
        if sid := r.headers.get("mcp-session-id"):
            headers["Mcp-Session-Id"] = sid
        if not i:
            return
        for line in r.text.splitlines():
            line = line.removeprefix("data:").strip()
            if not line.startswith("{"):
                continue
            obj = json.loads(line)
            if obj.get("id") == i and "result" in obj:
                return obj["result"]
        raise SearchError("Upwork 未返回可解析的搜索结果。")

    init = rpc(
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "Zhijian Local Search", "version": "0.1"},
        },
        1,
    )
    headers["MCP-Protocol-Version"] = init["protocolVersion"]
    rpc("notifications/initialized", {})
    result = rpc(
        "tools/call",
        {
            "name": "upwork__find_jobs",
            "arguments": {"org_uid": uid, "action": action, "params": params},
        },
        2,
    )
    obj = json.loads(result["content"][0]["text"])
    if action == "get":
        if result.get("isError") or not obj.get("data", {}).get(
            "marketplaceJobPosting"
        ):
            raise SearchError("未能取得任务详情，可能已下架或受限。没有调用 DeepSeek。")
        return obj
    if result.get("isError") or "jobs" not in obj:
        raise SearchError("Upwork 查询未成功，请检查关键词或稍后重试。")
    return obj["jobs"]


def search(owner, term, mode):
    uid = org(owner)
    if not uid:
        raise PermissionError
    term = term.strip()
    if (
        mode not in ("title", "query")
        or not term
        or len(term) > 120
        or (mode == "title" and len(term.split()) > 3)
    ):
        raise SearchError("标题搜索请填 1～3 个关键词。较长的关键词可以改用全文搜索。")
    return _request(uid, "search", {mode: term, "sort": "recency", "limit": 8})


def detail(owner, job_id):
    uid = org(owner)
    if not uid:
        raise PermissionError
    return _request(uid, "get", {"id": job_id})


def _request(uid, action, params):
    if not LOCK.acquire(False):
        raise SearchError("上一次搜索还在进行，请稍候。")
    try:
        with httpx.Client(
            timeout=22, transport=httpx.HTTPTransport(retries=1)
        ) as client:
            for retry in (False, True):
                try:
                    return search_once(
                        client, access(client, retry), uid, params, action
                    )
                except httpx.HTTPStatusError as e:
                    if e.response.status_code != 401:
                        raise
            raise SearchError(AUTH)
    except (httpx.HTTPError, OSError, KeyError, ValueError, TypeError, IndexError) as e:
        raise SearchError("连接 Upwork 失败，请稍后重试。") from e
    finally:
        LOCK.release()


def display(job):
    u = urlsplit(job["url"])
    if (
        u.scheme != "https"
        or u.netloc not in ("www.upwork.com", "upwork.com")
        or not u.path.startswith(("/jobs/", "/freelance-jobs/apply/"))
    ):
        raise ValueError("invalid job URL")
    when = job.get("published_date") or job.get("created_date")
    client = job.get("client") or {}
    return {
        "id": str(job.get("id", "")),
        "url": job["url"],
        "title": job["title"],
        "budget": job.get("budget") or "未标明",
        "hourly": job.get("job_type") == "hourly",
        "proposals": job.get("proposals_tier") or "未知",
        "published": datetime.fromisoformat(when)
        .astimezone(ZoneInfo("Asia/Taipei"))
        .strftime("%m-%d %H:%M")
        if when
        else "未知",
        "desc": (job.get("description_snippet") or "")
        .replace("<untrusted_participant_content>", "")
        .replace("</untrusted_participant_content>", "")
        .strip(),
        "rating": client.get("rating"),
        "reviews": client.get("total_reviews"),
        "verified": client.get("verification_status") == "VERIFIED",
        "spent": client.get("total_spent"),
        "hired": (job.get("job_activity") or {}).get("total_hired"),
    }
