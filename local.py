"""Start a local web process and one scheduler without installing boot services."""

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from zhijian.db import engine, init


async def prepare():
    await init()
    await engine.dispose()


def ensure(name, args):
    pidfile = Path("evidence", name + ".pid")
    if pidfile.exists():
        pid = int(pidfile.read_text())
        cmd = subprocess.run(
            ["ps", "-p", str(pid), "-o", "command="],
            check=False,
            capture_output=True,
            text=True,
        ).stdout
        if " ".join(args) in cmd:
            return
    with Path("evidence", name + ".log").open("a") as log:
        child = subprocess.Popen(
            [sys.executable, "-m", *args],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
        pidfile.write_text(str(child.pid))
        time.sleep(1)
        if child.poll() is not None:
            raise SystemExit(f"{name} 未能启动，请检查 evidence/{name}.log")


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    Path("evidence").mkdir(exist_ok=True)
    asyncio.run(prepare())
    ensure(
        "web", ["uvicorn", "zhijian.web:app", "--host", "127.0.0.1", "--port", "8788"]
    )
    ensure("worker", ["zhijian.worker"])
    for attempt in range(30):
        try:
            with urlopen("http://127.0.0.1:8788/", timeout=5) as response:
                print("知涧已启动", response.status)
                break
        except URLError:
            if attempt == 29:
                raise
            time.sleep(0.5)
