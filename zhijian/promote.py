"""Local operator only. Prove account ownership before enabling review."""

import asyncio
from getpass import getpass

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import text

from .db import engine


async def main():
    name = input("已注册的本机用户名：").strip().lower()
    password = getpass("密码（输入时不显示）：")
    async with engine.begin() as c:
        row = (
            await c.execute(
                text("SELECT id,password_hash FROM users WHERE name=:name FOR UPDATE"),
                {"name": name},
            )
        ).first()
        try:
            if not row or not PasswordHasher().verify(row.password_hash, password):
                raise VerifyMismatchError()
        except VerifyMismatchError:
            raise SystemExit("账号或密码不正确，请先在本机注册。") from None
        await c.execute(
            text("UPDATE users SET is_admin=true WHERE id=:id"), {"id": row.id}
        )
    print("已设置为本机管理员。刷新知涧页面即可看到待审稿件。")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
