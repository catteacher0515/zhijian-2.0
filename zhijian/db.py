import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
engine = create_async_engine(
    os.getenv("ZHIJIAN_DATABASE_URL")
    or f"postgresql+asyncpg://postgres:{os.environ['PG_PASSWORD']}@127.0.0.1:55438/zhijian",
    pool_pre_ping=True,
)


async def init():
    async with engine.begin() as conn:
        for stmt in (ROOT / "schema.sql").read_text().split(";"):
            if stmt.strip():
                await conn.execute(text(stmt))
