import asyncio
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import private, upwork
from .business import sections
from .db import ROOT, engine
from .demand import read as read_leads
from .editor import add_fact, publish
from .feeds import FEEDS
from .focus import CHANNELS, TOPICS

PUBLIC = os.getenv("ZHIJIAN_PUBLIC") == "1"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
if PUBLIC:
    app.include_router(private.router)
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ["SESSION_KEY"],
    session_cookie="zj2",
    same_site="strict",
    https_only=PUBLIC,
)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["zhijianhub.cn"] if PUBLIC else ["localhost", "127.0.0.1"],
)
templates = Jinja2Templates(directory=ROOT / "zhijian/templates")
app.mount("/static", StaticFiles(directory=ROOT / "zhijian/static"), name="static")
tz = ZoneInfo("Asia/Taipei")
ph = PasswordHasher()
templates.env.globals.update(
    sections=sections,
    feeds=FEEDS,
    public_site=PUBLIC,
    topics={k: v for k, v in TOPICS.items() if not PUBLIC or k != "money"},
    active=CHANNELS,
    local=lambda t: t.astimezone(tz),
)


def go(url="/"):
    return RedirectResponse(url, 303)


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method == "POST" and request.headers.get("origin") != str(
        request.base_url
    ).rstrip("/"):
        return Response(status_code=403)
    response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "same-origin",
        }
    )
    return response


async def current(request: Request):
    if not request.session.get("id"):
        return None
    async with engine.connect() as c:
        return (
            await c.execute(
                text("SELECT id,name,is_admin FROM users WHERE id=:id"),
                {"id": request.session["id"]},
            )
        ).first()


async def admin(user=Depends(current)):
    if not user:
        raise HTTPException(401)
    if not user.is_admin:
        raise HTTPException(403)
    return user.name


def auth_page(request, msg=""):
    return templates.TemplateResponse(
        request=request, name="auth.html", context={"msg": msg}
    )


@app.post("/account")
async def account(
    request: Request,
    name: str = Form(min_length=2, max_length=32),
    password: str = Form(min_length=8, max_length=128),
    mode: str = Form(),
):
    name = name.strip().lower()
    if len(name) < 2:
        return auth_page(request, "用户名至少两个字符")
    if mode == "register":
        hashed = await asyncio.to_thread(ph.hash, password)
        async with engine.begin() as c:
            uid = await c.scalar(
                text(
                    "INSERT INTO users(name,password_hash) VALUES(:n,:p) ON CONFLICT DO NOTHING RETURNING id"
                ),
                {"n": name, "p": hashed},
            )
        if not uid:
            return auth_page(request, "用户名已存在，请登录或换一个名字")
    else:
        async with engine.connect() as c:
            row = (
                await c.execute(
                    text("SELECT id,password_hash FROM users WHERE name=:n"),
                    {"n": name},
                )
            ).first()
        try:
            if not row or not await asyncio.to_thread(
                ph.verify, row.password_hash, password
            ):
                raise VerifyMismatchError()
        except VerifyMismatchError:
            return auth_page(request, "用户名或密码不正确")
        uid = row.id
    request.session.clear()
    request.session["id"] = uid
    return go()


@app.post("/logout")
async def logout(request: Request):
    request.session.clear()
    return go()


@app.post("/admin/publish")
async def approve(revisions: list[int] = Form(), actor=Depends(admin)):
    async with engine.begin() as c:
        await publish(c, revisions, actor)
    return go("/?view=review")


@app.post("/admin/facts")
async def fact(
    event: str = Form(max_length=120),
    headline: str = Form(max_length=200),
    reason: str = Form(max_length=600),
    articles: str = Form(max_length=120),
    day: date | None = Form(None),
    actor=Depends(admin),
):
    try:
        ids = [int(i) for i in articles.replace("，", ",").split(",")]
    except ValueError:
        raise HTTPException(422, "请用逗号分隔文章编号")
    async with engine.begin() as c:
        await add_fact(c, actor, event, headline, reason, ids, day)
    return go("/?view=events")


@app.post("/me/feedback/{article_id}")
async def feedback(
    article_id: int,
    revision: int = Form(),
    verdict: str = Form(),
    user=Depends(current),
):
    if not user:
        raise HTTPException(401)
    if verdict not in {"worth", "skip", "known", "clear"}:
        raise HTTPException(422)
    args = {"owner": user.id, "id": article_id, "rev": revision, "vote": verdict}
    async with engine.begin() as c:
        if not await c.scalar(
            text(
                "SELECT 1 FROM publications WHERE article_id=:id AND revision_id=:rev AND (owner_id IS NULL OR owner_id=:owner) FOR SHARE"
            ),
            args,
        ):
            raise HTTPException(409, "请刷新后重试")
        if verdict == "clear":
            await c.execute(
                text(
                    "DELETE FROM read_feedback WHERE owner_id=:owner AND article_id=:id AND revision_id=:rev"
                ),
                args,
            )
        else:
            await c.execute(
                text("""INSERT INTO read_feedback(owner_id,article_id,revision_id,verdict) VALUES(:owner,:id,:rev,:vote)
              ON CONFLICT(owner_id,article_id) DO UPDATE SET revision_id=excluded.revision_id,verdict=excluded.verdict,updated_at=now()"""),
                args,
            )
    return {"verdict": verdict}


async def page_data(c, view, source, before, day, owner=None, topic=""):
    rows = []
    next_id = None
    if view in ("feed", "focus"):
        conditions = ["(p.owner_id IS NULL OR p.owner_id=:owner)"]
        # Prioritize posts within each local calendar day, keeping a stable cursor.
        order = "p.display_time,p.article_id"
        if view == "focus":
            order = (
                "(p.display_time AT TIME ZONE 'Asia/Taipei')::date,(r.focus->>'handle' IS NOT NULL),"
                + order
            )
            conditions.append(
                "r.focus IS NOT NULL AND a.source<>'hn' AND (m.notes->>'excluded') IS DISTINCT FROM 'true'"
            )
            if topic == "money":
                order = "p.visible_at,p.display_time,p.article_id"
                conditions.append(
                    "a.source='xmoney' AND r.focus->'proof' ?& ARRAY['channel','price','sales']"
                )
            elif topic == "x":
                conditions.append("r.focus->>'handle' IS NOT NULL")
            elif topic == "khazix":
                conditions.append("strpos(r.focus->>'byline','数字生命卡兹克')>0")
            elif topic == "maker":
                conditions.append("""(r.focus->>'topic'='maker' OR
                (r.focus->>'topic'='money' AND r.title ~ '创作|作品|做出|做了个|独立开发'))""")
            elif topic:
                conditions.append("r.focus->>'topic'=:topic")
            else:
                conditions.append("""(a.source NOT IN ('hot','stream') OR
                    r.focus->>'byline' LIKE '%卡兹克%' OR
                    r.title ~ '创作|玩法|实测|亲测|教程|复刻|复原|作品|做出|做了个|首单|变现|赚钱|拍电影|视频生成|生成视频|剪辑|配音|口播|分镜|动画|开源工具|免费工具')""")
        if source:
            conditions.append("a.source=:s")
        if before:
            conditions.append(
                f"({order})<(SELECT {order} FROM publications p JOIN revisions r ON r.id=p.revision_id WHERE p.article_id=:before AND (p.owner_id IS NULL OR p.owner_id=:owner))"
            )
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        rows = (
            (
                await c.execute(
                    text(
                        """SELECT p.article_id,p.revision_id,b.verdict,a.original_url,a.source,r.focus,r.title,r.excerpt,z.title zh_title,z.summary zh_summary,r.published,p.display_time,p.visible_at,p.owner_id,m.notes
          FROM publications p LEFT JOIN money_notes m ON m.revision_id=p.revision_id AND m.owner_id=:owner AND (p.owner_id=m.owner_id OR p.owner_id IS NULL) JOIN articles a ON a.id=p.article_id JOIN revisions r ON r.id=p.revision_id LEFT JOIN chinese_editions z ON z.revision_id=r.id LEFT JOIN read_feedback b ON b.revision_id=p.revision_id AND b.owner_id=:owner AND b.article_id=p.article_id"""
                        + where
                        + f" ORDER BY ({order}) DESC LIMIT 16"
                    ),
                    {"topic": topic, "s": source, "before": before, "owner": owner},
                )
            )
            .mappings()
            .all()
        )
        if len(rows) > 15:
            rows = rows[:15]
            next_id = rows[-1].article_id
    elif view in ("events", "daily"):
        rows = (
            (
                await c.execute(
                    text("""SELECT e.title event,f.id,f.headline,f.reason,f.edition,max(p.display_time) display_time,
          json_agg(json_build_object('article_id',a.id,'revision_id',r.id,'verdict',b.verdict,'url',a.original_url,'title',coalesce(z.title,r.title),'source',a.source)
          ORDER BY p.display_time DESC) links
          FROM facts f JOIN events e ON e.id=f.event_id JOIN reports l ON l.fact_id=f.id
          JOIN publications p ON p.article_id=l.article_id AND p.owner_id IS NULL JOIN articles a ON a.id=p.article_id
          JOIN revisions r ON r.id=p.revision_id LEFT JOIN chinese_editions z ON z.revision_id=r.id LEFT JOIN read_feedback b ON b.article_id=a.id AND b.owner_id=:owner AND b.revision_id=r.id WHERE (:all OR f.edition=:day)
          GROUP BY e.id,f.id ORDER BY max(max(p.display_time)) OVER(PARTITION BY e.id) DESC,e.id,display_time DESC"""),
                    {"all": view == "events", "day": day, "owner": owner},
                )
            )
            .mappings()
            .all()
        )
    elif view == "review":
        rows = (
            (
                await c.execute(
                    text("""SELECT a.source,a.original_url,a.id article_id,r.id,r.focus,r.title,r.excerpt FROM articles a
          JOIN LATERAL (SELECT * FROM revisions WHERE article_id=a.id ORDER BY id DESC LIMIT 1) r ON true
          LEFT JOIN publications p ON p.article_id=a.id WHERE p.owner_id IS NULL AND p.revision_id IS DISTINCT FROM r.id ORDER BY r.id DESC LIMIT 100""")
                )
            )
            .mappings()
            .all()
        )
    return rows, next_id


@app.get("/")
async def index(
    request: Request,
    view: str = "focus",
    topic: str = "",
    source: str = "",
    before: int = 0,
    day: date | None = None,
    user=Depends(current),
):
    if not user:
        return auth_page(request)
    personal = not PUBLIC or private.allowed(user.id)
    if (
        PUBLIC
        and not personal
        and (topic in ("money", "demand") or source in ("xmoney", "hnmoney"))
    ):
        raise HTTPException(404)
    if view == "review" and not user.is_admin:
        raise HTTPException(403)
    if source and view == "focus":
        view = "feed"
    if topic and topic not in TOPICS and topic != "demand":
        raise HTTPException(404)
    if view not in ("focus", "events", "daily", "feed", "review") or (
        source and source not in FEEDS
    ):
        raise HTTPException(404)
    async with engine.connect() as c:
        days = (
            (
                await c.execute(
                    text(
                        "SELECT DISTINCT edition FROM facts WHERE edition IS NOT NULL ORDER BY edition DESC LIMIT 30"
                    )
                )
            )
            .scalars()
            .all()
        )
        day = day or (days[0] if days else datetime.now(tz).date())
        today = datetime.now(tz).date()
        deliveries = 0
        snap = (
            private.snapshot(user.id)
            if PUBLIC and topic in ("money", "demand")
            else None
        )
        if snap and topic == "money":
            if view != "focus":
                raise HTTPException(404)
            for row in snap["rows"]:
                for field in ("visible_at", "published", "display_time"):
                    if row[field]:
                        row[field] = datetime.fromisoformat(row[field])
            deliveries = sum(
                row["visible_at"].astimezone(tz).date() == today for row in snap["rows"]
            )
        elif topic == "money":
            deliveries = await c.scalar(
                text("""SELECT count(*) FROM publications p JOIN articles a ON a.id=p.article_id
               WHERE a.source='xmoney' AND owner_id=:owner AND NOT EXISTS (SELECT 1 FROM money_notes n WHERE n.revision_id=p.revision_id AND n.owner_id=:owner AND n.notes->>'excluded'='true') AND (visible_at AT TIME ZONE 'Asia/Taipei')::date=:today"""),
                {"owner": user.id, "today": today},
            )
        if topic == "demand" and view != "focus":
            raise HTTPException(404)
        if snap and topic == "money":
            rows, next_id = snap["rows"], None
        elif topic == "demand":
            rows, next_id = [], None
        else:
            rows, next_id = await page_data(
                c, view, source, before, day, user.id, topic
            )
        sources = (
            (
                await c.execute(
                    text("""SELECT s.code,s.last_ok,s.error,count(p.article_id) total FROM sources s
          LEFT JOIN articles a ON a.source=s.code LEFT JOIN publications p ON p.article_id=a.id AND (p.owner_id IS NULL OR p.owner_id=:owner) GROUP BY s.code ORDER BY s.code"""),
                    {"owner": user.id},
                )
            )
            .mappings()
            .all()
        )
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "user": user,
            "rows": rows,
            "next_id": next_id,
            "view": view,
            "today": today,
            "deliveries": deliveries,
            "personal": personal,
            "topics": TOPICS if personal else templates.env.globals["topics"],
            "connected": (personal if PUBLIC else bool(upwork.org(user.id)))
            if topic == "demand"
            else False,
            "leads": (snap["leads"] if snap else read_leads(user.id))
            if topic == "demand"
            else None,
            "topic": topic,
            "source": source,
            "sources": sources,
            "day": day,
            "days": days,
        },
    )


@app.post("/upwork/search")
async def upwork_search(
    request: Request,
    term: str = Form(max_length=120),
    mode: str = Form("title"),
    user=Depends(current),
):
    if not user or not (private.allowed(user.id) if PUBLIC else upwork.org(user.id)):
        raise HTTPException(403)
    response = await index(request, topic="demand", user=user)
    ctx = response.context.copy()
    ctx.update(term=term, mode=mode, searched=True, results=[])
    try:
        if PUBLIC:
            ctx["results"] = await private.call(user.id, "search", term=term, mode=mode)
        else:
            jobs = await asyncio.to_thread(upwork.search, user.id, term, mode)
            ctx["results"] = [upwork.display(j) for j in jobs]
    except HTTPException as exc:
        ctx["search_error"] = exc.detail
    except upwork.SearchError as exc:
        ctx["search_error"] = str(exc)
    except (KeyError, TypeError, ValueError):
        ctx["search_error"] = "职位字段发生变化，暂时无法显示。"
    return templates.TemplateResponse(request=request, name="index.html", context=ctx)


@app.post("/upwork/analyze/{jid}")
async def analyze_job(jid: str, user=Depends(current)):
    from .job_analysis import analyze

    if not user or not (private.allowed(user.id) if PUBLIC else upwork.org(user.id)):
        raise HTTPException(403, "请使用已授权 Upwork 的账号登录。")
    if PUBLIC:
        return await private.call(user.id, "analyze", jid=jid)
    return await analyze(user.id, jid)
