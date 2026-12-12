"""Stable GitHub Releases only. Install after an explicit click."""
import os
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
import httpx

VERSION = "1.2.1"
REPO = "Deka-dev93/zapret-oneclick"
ASSET = "ZapretOneClick.exe"


def parse(data):
    if data["draft"] or data["prerelease"]:
        return None
    tag = data["tag_name"]
    if not re.fullmatch(r"v?\d+\.\d+\.\d+", tag):
        raise ValueError("Недопустимый номер версии")
    version = tag.lstrip("v")
    if tuple(map(int, version.split("."))) <= tuple(map(int, VERSION.split("."))):
        return None
    asset, = [a for a in data["assets"] if a["name"] == ASSET]
    url = f"https://github.com/{REPO}/releases/download/{tag}/{ASSET}"
    if asset["browser_download_url"] != url or not 0 < asset["size"] <= 300_000_000:
        raise ValueError("Неизвестный файл релиза")
    if not re.fullmatch("sha256:[a-f0-9]{64}", asset.get("digest") or ""):
        raise ValueError("Нет SHA-256")
    return version, url, asset["size"], asset["digest"][7:]


def check():
    response = httpx.get(f"https://api.github.com/repos/{REPO}/releases/latest",
                         headers={"User-Agent": "ZapretOneClick/" + VERSION}, timeout=18)
    response.raise_for_status()
    return parse(response.json())


def prepare(release, progress):
    if not getattr(sys, "frozen", False):
        raise RuntimeError("Установка доступна в EXE")
    _, url, size, sha = release
    target = Path(sys.executable)
    stage = child = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False) as out:
            stage = Path(out.name)
            with httpx.stream("GET", url, follow_redirects=True, timeout=40) as response:
                response.raise_for_status()
                if response.url.scheme != "https":
                    raise ValueError("Требуется HTTPS")
                last = -1
                for chunk in response.iter_bytes(131072):
                    if out.tell()+len(chunk) > size:
                        raise ValueError("Неверный размер")
                    out.write(chunk)
                    percent = out.tell()*100//size
                    if percent != last:
                        progress(f"Загрузка {percent}%")
                        last = percent
                if out.tell() != size:
                    raise ValueError("Неполная загрузка")
        progress("Проверка SHA-256…")
        command = Path(__file__).with_name("InstallUpdate.ps1").read_text("utf8")
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        env = dict(os.environ, RELEASE_TARGET=str(target), RELEASE_PID=str(os.getpid()),
                   RELEASE_STAGE=str(stage), RELEASE_SHA=sha, PYINSTALLER_RESET_ENVIRONMENT="1")
        child = subprocess.Popen([str(shell), "-NoProfile", "-NonInteractive", "-Command", command],
                                 env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        timer = threading.Timer(45, child.kill)
        timer.start()
        try:
            if child.stdout.readline().strip() != b"READY":
                raise ValueError("Не удалось проверить обновление")
        finally:
            timer.cancel()
        return child
    except Exception:
        if child:
            child.stdin.close()
        if stage:
            stage.unlink(missing_ok=True)
        raise
