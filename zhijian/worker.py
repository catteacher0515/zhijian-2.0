import argparse
import asyncio
import hashlib
import json
import time
import uuid
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from xml.etree.ElementTree import ParseError

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import text

from .db import ROOT, engine, init
from .feeds import FEEDS, download, parse
from .focus import CHANNELS


async def ingest(conn, source, rows, first):
    # Lock conflicting identities in a consistent order across overlapping batches.
    if first and source not in CHANNELS and len(rows) > 10:
        await conn.execute(
            text("""INSERT INTO initial_history VALUES(:source,:key)
            ON CONFLICT DO NOTHING"""),
            rows[10:],
        )
        rows = rows[:10]
    payload = json.dumps(rows, default=str)
    incoming = """SELECT * FROM jsonb_to_recordset(CAST(:data AS jsonb))
    AS x(key text,url text,title text,excerpt text,published timestamptz,hash text,focus jsonb)
    WHERE NOT EXISTS(SELECT 1 FROM initial_history h WHERE h.source=:src AND h.identity_key=x.key)"""
    params = {"data": payload, "src": source}
    changed = (
        (
            await conn.execute(
                text(f"""WITH input AS ({incoming}), changed AS (
        INSERT INTO articles(identity_key,source,original_url,latest_hash)
        SELECT key,:src,url,hash FROM input ORDER BY key
        ON CONFLICT(identity_key) DO UPDATE SET latest_hash=excluded.latest_hash
        WHERE articles.latest_hash<>excluded.latest_hash AND articles.source=excluded.source
        RETURNING id,identity_key)
        INSERT INTO revisions(article_id,title,excerpt,published,hash,focus)
        SELECT id,title,excerpt,published,hash,focus FROM changed JOIN input ON key=identity_key
        RETURNING article_id"""),
                params,
            )
        )
        .scalars()
        .all()
    )
    await conn.execute(
        text(f"""WITH input AS ({incoming})
      INSERT INTO discoveries(source,article_id,original_url)
      SELECT :src,a.id,i.url FROM input i JOIN articles a ON a.identity_key=i.key
      ON CONFLICT DO NOTHING"""),
        params,
    )
    created = 0
    if changed:
        created = await conn.scalar(
            text("""SELECT count(*) FROM (
            SELECT article_id FROM revisions WHERE article_id=ANY(:ids)
            GROUP BY article_id HAVING count(*)=1) n"""),
            {"ids": changed},
        )
    return {"created": created, "revised": len(changed) - created}


async def claim(source, force):
    async with engine.begin() as c:
        await c.execute(
            text("INSERT INTO sources(code) VALUES(:s) ON CONFLICT DO NOTHING"),
            {"s": source},
        )
        return (
            (
                await c.execute(
                    text("""UPDATE sources SET last_attempt=now(),lease=:token,
          next_at=now()+interval '5 minutes' WHERE code=:s AND
          (next_at<=now() OR (:force AND lease IS NULL)) RETURNING *"""),
                    {"s": source, "token": uuid.uuid4().hex, "force": force},
                )
            )
            .mappings()
            .first()
        )


def retry_delay(exc, failures):
    if isinstance(exc, httpx.HTTPStatusError):
        raw = exc.response.headers.get("Retry-After", "")
        if raw.isdigit():
            return max(60, int(raw))
        if raw:
            try:
                return max(
                    60,
                    int(
                        (parsedate_to_datetime(raw) - datetime.now(UTC)).total_seconds()
                    ),
                )
            except (TypeError, ValueError, OverflowError):
                pass
    return (300, 900, 3600)[min(failures, 2)]


async def collect(client, s, force=False):
    state = await claim(s, force)
    if not state:
        return
    start = time.monotonic()
    stats = {}
    outcome = "ok"
    delay = 3600
    response = {}
    try:
        headers = {
            k: v
            for k, v in [
                ("If-None-Match", state.etag),
                ("If-Modified-Since", state.modified),
            ]
            if v and not force
        }
        data, response = await download(client, FEEDS[s][1], headers)
        if data:
            folder = ROOT / "evidence" / "feeds" / s
            folder.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256(data).hexdigest()
            (folder / (digest + ".xml")).write_bytes(data)
            stats["snapshot"] = digest
        if data is None:
            outcome = "unchanged"
        else:
            rows, bad = await asyncio.to_thread(parse, data, s, False)
            stats.update(valid=len(rows), invalid=bad)
    except (httpx.HTTPError, TimeoutError, ValueError, ParseError, OSError) as exc:
        outcome = "failure"
        stats["error"] = type(exc).__name__ + (
            f" {exc.response.status_code}"
            if isinstance(exc, httpx.HTTPStatusError)
            else ""
        )
        delay = retry_delay(exc, state.failures)
    async with engine.begin() as c:
        if not await c.scalar(
            text("SELECT 1 FROM sources WHERE code=:s AND lease=:token FOR UPDATE"),
            {"s": s, "token": state.lease},
        ):
            return
        if outcome == "ok":
            stats.update(await ingest(c, s, rows, state.last_ok is None))
        params = {
            "s": s,
            "outcome": outcome,
            "error": stats.get("error"),
            "delay": delay,
            "new": bool(stats.get("created")),
            "etag": response.get("etag"),
            "modified": response.get("last-modified"),
            "counts": json.dumps(stats),
            "ms": int((time.monotonic() - start) * 1000),
        }
        await c.execute(
            text("""UPDATE sources SET lease=NULL,next_at=now()+make_interval(secs=>:delay),
           failures=CASE WHEN :outcome='failure' THEN failures+1 ELSE 0 END,error=:error,
           last_ok=CASE WHEN :outcome='failure' THEN last_ok ELSE now() END,
           last_new=CASE WHEN :new THEN now() ELSE last_new END,
           etag=CASE WHEN :outcome='ok' THEN :etag ELSE etag END,
           modified=CASE WHEN :outcome='ok' THEN :modified ELSE modified END WHERE code=:s"""),
            params,
        )
        await c.execute(
            text("""INSERT INTO fetch_runs(source,outcome,counts,elapsed_ms)
          VALUES(:s,:outcome,CAST(:counts AS jsonb),:ms)"""),
            params,
        )
    print(
        json.dumps(dict(source=s, outcome=outcome, ms=params["ms"], **stats)),
        flush=True,
    )


async def cycle(force=False):
    async with httpx.AsyncClient(
        timeout=25, limits=httpx.Limits(max_connections=3)
    ) as client:
        results = await asyncio.gather(
            *(collect(client, s, force) for s in CHANNELS), return_exceptions=True
        )
        for result in results:
            if isinstance(result, BaseException):
                raise result


async def poll_source(source):
    async with httpx.AsyncClient(timeout=25) as client:
        await collect(client, source)


async def main():
    flags = argparse.ArgumentParser()
    flags.add_argument("--once", action="store_true")
    args = flags.parse_args()
    await init()
    if args.once:
        await cycle(True)
    else:
        scheduler = AsyncIOScheduler(timezone="Asia/Taipei")
        # A slow feed must not delay the other sources' next poll.
        for source in CHANNELS:
            scheduler.add_job(
                poll_source,
                "cron",
                args=[source],
                id=source,
                hour="10,22",
                minute=0,
                misfire_grace_time=3600,
                max_instances=1,
                coalesce=True,
            )
        scheduler.start()
        await asyncio.Event().wait()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
