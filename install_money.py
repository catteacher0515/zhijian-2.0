"""Install a per-login local schedule for one existing reader."""

import argparse
import asyncio
import os
import plistlib
import subprocess
from pathlib import Path

from sqlalchemy import text

from zhijian.db import ROOT, engine

LABEL = "local.zhijian.money"


async def resolve(name):
    async with engine.connect() as c:
        owner = await c.scalar(
            text("SELECT id FROM users WHERE name=:name"), {"name": name}
        )
    await engine.dispose()
    if not owner:
        raise SystemExit("未找到本机账号")
    return owner


def install(owner):
    path = Path.home() / "Library" / "LaunchAgents" / (LABEL + ".plist")
    path.parent.mkdir(exist_ok=True, parents=True)
    log = ROOT / "evidence" / "money-daily" / "schedule.log"
    log.parent.mkdir(exist_ok=True, parents=True)
    config = {
        "Label": LABEL,
        "ProgramArguments": ["/bin/zsh", str(ROOT / "daily-money.zsh"), str(owner)],
        "StartCalendarInterval": [{"Hour": h, "Minute": 0} for h in (8, 12, 19)],
        "RunAtLoad": True,
        "WorkingDirectory": str(ROOT),
        "ProcessType": "Background",
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    }
    with path.open("xb") as f:
        plistlib.dump(config, f)
    subprocess.run(
        ["launchctl", "bootstrap", f"gui/{os.getuid()}", str(path)], check=True
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("reader")
    install(asyncio.run(resolve(parser.parse_args().reader)))
