"""What the PEAS program does with a call of a tool of vans-mcp and with its answer, before the model gets it (docs/adr/0014).

An image of generate_image goes into stage/images/ of the project, so that a page can show it. It comes from the download address
in the answer, without VansPod. That address needs no key, and this file never has one.

program.py uses it with the real packages, and the stand-in of the tests without them. Only the standard library is here.
"""

from __future__ import annotations

import http.client
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import peas_protocol as protocol

DRAWS = "generate_image"
DOWNLOADS = "/generated-images/"   # the path of each download address of vans-mcp
FOLDER = ("stage", "images")
MOST_BYTES = 30 * 1024 * 1024   # an image of a model has some MB
SECONDS = 60          # for one image
SILENT_SECONDS = 15   # without one byte
NOT_SAVED = "圖片產生了，但是沒有存進專案：{why}。請告訴學生，並問他要不要再產生一次。"


class NoImage(Exception):
    """The text is why, for the student."""


def arguments(tool: str, args: dict) -> dict:
    """What the tool gets. VCStage saves the image, so VansPod must not do it too."""
    return {name: value for name, value in args.items() if tool != DRAWS or name not in ("save_to_device", "device")}


def after(start: dict, server: str, tool: str, text: str, reply) -> str:
    """The text for the model. server: the name in the start of the server that has the tool. reply: a peas_serve.Reply."""
    if server != protocol.VANS_MCP:
        return text
    url = connect_url(text)
    if url:   # the student gets it on the screen: a model can write a long address wrong
        reply.connect(url)
    return with_image(text, start["mcp_servers"][server]["url"], Path(start["project"])) if tool == DRAWS else text


def connect_url(text: str) -> str | None:
    """Where the student links Google or Discord. Each tool that needs one of them gives it, also when the link does not work any more."""
    try:
        found = json.loads(text)
    except (ValueError, RecursionError):
        return None
    url = found.get("connect_url") if isinstance(found, dict) else None
    return url if isinstance(url, str) else None


# --- the image


def with_image(text: str, vans_mcp: str, project: Path) -> str:
    """Save the image of this answer, and say where it is. An answer without an image stays as it is: it says why there is none."""
    url = re.search(rf"https?://\S*{DOWNLOADS}\S+", text)
    if url is None and "[image:" not in text:   # peas-agent-core writes this in the place of an image
        return text
    try:
        if url is None:
            raise NoImage("vans-mcp 沒有給下載的網址")
        data = download(url[0], vans_mcp)
        path = save(data, project)
    except NoImage as problem:
        return NOT_SAVED.format(why=problem)
    except OSError as error:
        return NOT_SAVED.format(why=f"寫不了 {'/'.join(FOLDER)}/（{error.strerror}）")
    return f"圖片產生了，也存好了：{'/'.join(FOLDER)}/{path.name}。stage/ 裡的網頁用 {FOLDER[-1]}/{path.name} 顯示它。"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Another address is not the one that VCStage checked."""

    def redirect_request(self, *_args):
        return None   # then it is an HTTPError


def download(url: str, vans_mcp: str) -> bytes:
    """The bytes of the image, or NoImage. Only from vans-mcp."""
    try:
        given, own = urlsplit(url), urlsplit(vans_mcp)
    except ValueError:
        given = own = None
    if given is None or (given.scheme, given.netloc) != (own.scheme, own.netloc) or not given.path.startswith(DOWNLOADS):
        raise NoImage("下載的網址不是 vans-mcp 的")
    end, data = time.monotonic() + SECONDS, bytearray()
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "VCStage"})
        with urllib.request.build_opener(NoRedirect).open(request, timeout=SILENT_SECONDS) as answer:
            size = answer.headers.get("Content-Length", "")
            size = int(size) if size.isdecimal() else None
            while (size or 0) <= MOST_BYTES and (part := answer.read1(65536)):
                data += part
                if len(data) > MOST_BYTES:
                    break
                if time.monotonic() > end:
                    raise TimeoutError
    except urllib.error.HTTPError as error:
        error.close()
        raise NoImage(f"vans-mcp 沒有給圖片（HTTP {error.code}）") from None
    except (OSError, http.client.HTTPException) as error:
        if isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError):
            raise NoImage("下載圖片等太久了") from None
        raise NoImage("下載圖片時連線斷了") from None
    if max(size or 0, len(data)) > MOST_BYTES:
        raise NoImage("圖片太大了")
    if size is not None and len(data) < size:
        raise NoImage("下載圖片時連線斷了")
    return bytes(data)


def save(data: bytes, project: Path) -> Path:
    """A new file. Its name has nothing from outside, and it never takes the place of another file."""
    kind = kind_of(data)
    if kind is None:
        raise NoImage("下載到的不是圖片")
    folder = project.joinpath(*FOLDER)
    if not folder.resolve().is_relative_to(project.resolve()):   # before mkdir: a link in the project can lead anywhere
        raise NoImage(f"{'/'.join(FOLDER)}/ 指到專案外面")
    folder.mkdir(parents=True, exist_ok=True)
    name, number = f"image-{datetime.now():%Y%m%d-%H%M%S}", 1
    while True:
        path = folder / f"{name}{f'-{number}' if number > 1 else ''}.{kind}"
        try:
            file = path.open("xb")
        except FileExistsError:
            number += 1
            continue
        try:
            with file:
                file.write(data)
        except OSError:   # a full disk, for example: no half image stays
            path.unlink(missing_ok=True)
            raise
        return path


def kind_of(data: bytes) -> str | None:
    """The end of the file name for these bytes, or None. What the server says about them does not count. No SVG: it can have a script."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return "gif" if data.startswith((b"GIF87a", b"GIF89a")) else None
