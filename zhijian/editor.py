from fastapi import HTTPException
from sqlalchemy import text


async def publish(c, ids, actor):
    if not ids:
        raise HTTPException(422)
    count = await c.scalar(
        text("""WITH latest AS (
       SELECT DISTINCT ON (article_id) * FROM revisions ORDER BY article_id,id DESC
       ), saved AS (
       INSERT INTO publications(article_id,revision_id,display_time,editor)
       SELECT article_id,l.id,least(coalesce(l.published,a.discovered),a.discovered),:actor
       FROM latest l JOIN articles a ON a.id=l.article_id WHERE l.id=ANY(:ids)
       ON CONFLICT (article_id) DO UPDATE SET revision_id=excluded.revision_id,
          editor=excluded.editor,visible_at=now() WHERE publications.owner_id IS NULL AND publications.revision_id<excluded.revision_id
       RETURNING article_id) SELECT count(*) FROM saved"""),
        {"ids": ids, "actor": actor},
    )
    if count < len(set(ids)) and not await c.scalar(
        text(
            "SELECT count(*)=:n FROM publications WHERE owner_id IS NULL AND revision_id=ANY(:ids)"
        ),
        {"ids": ids, "n": len(set(ids))},
    ):
        raise HTTPException(409, "稿件已更新，请刷新后重试")
    return count


async def add_fact(c, actor, event, headline, reason, ids, day):
    if not ids or not event.strip() or not headline.strip():
        raise HTTPException(422)
    eid = await c.scalar(
        text("""INSERT INTO events(title) VALUES(:t) ON CONFLICT(title)
       DO UPDATE SET title=excluded.title RETURNING id"""),
        {"t": event.strip()},
    )
    if await c.scalar(
        text(
            "SELECT count(*) FROM publications WHERE owner_id IS NULL AND article_id=ANY(:ids)"
        ),
        {"ids": ids},
    ) != len(set(ids)):
        raise HTTPException(422, "请使用已入列的文章编号")
    fact = await c.scalar(
        text("""INSERT INTO facts(event_id,headline,reason,edition,editor)
        VALUES(:e,:h,:r,:day,:a) ON CONFLICT(event_id,headline) DO UPDATE SET
        reason=excluded.reason,edition=excluded.edition,editor=excluded.editor RETURNING id"""),
        {"e": eid, "h": headline.strip(), "r": reason, "day": day, "a": actor},
    )
    await c.execute(text("DELETE FROM reports WHERE fact_id=:id"), {"id": fact})
    await c.execute(
        text("INSERT INTO reports VALUES(:f,:i)"),
        [{"f": fact, "i": i} for i in set(ids)],
    )
