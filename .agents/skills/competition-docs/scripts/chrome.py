"""用電腦上的 Chrome 把 HTML 變成 PDF 或圖片。"""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from workspace import Stop

INSTALL = (
    "檢查和產生檔案都要用 Google Chrome。\n"
    "請安裝 Google Chrome（https://www.google.com/chrome/），再執行一次。\n"
    "已經安裝但還是看到這個訊息時，把環境變數 CHROME_PATH 設成 Chrome 執行檔的位置。"
)
OUTSIDE = (
    "請 Coding Agent 在沙箱外面再執行一次同一個指令。"
    "Coding Agent 問能不能執行時，請選「允許」。"
)
BLOCKED_BY_SANDBOX = f"沙箱擋住了 Chrome，所以它打不開。\n{OUTSIDE}"
# 沙箱不給權限時，Chrome 印出的錯誤。Windows 的文字跟著語言變，所以看號碼。
BLOCKED = ("(0x5)", "Permission denied", "Operation not permitted")
TIMEOUT_SECONDS = 120


def find_chrome() -> Path:
    if chosen := os.environ.get("CHROME_PATH"):
        candidates = [chosen]
    else:
        candidates = [
            str(Path(folder) / "Google/Chrome/Application/chrome.exe")
            for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
            if (folder := os.environ.get(name))
        ]
        candidates.append(
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        )
        candidates += [
            path
            for name in ("chrome", "google-chrome", "google-chrome-stable")
            if (path := shutil.which(name))
        ]
    for candidate in candidates:
        if Path(candidate).is_file():
            return Path(candidate)
    raise Stop(f"找不到 Google Chrome。\n{INSTALL}")


def print_pdf(chrome: Path, page: Path, target: Path) -> str:
    """把網頁印成 PDF。回傳網頁執行完的 HTML。"""
    # 頁首和頁尾會印出檔案位置，裡面可能有學生的帳號名稱。
    dom = _run(
        chrome,
        page,
        target,
        "--no-pdf-header-footer",
        "--dump-dom",
        f"--print-to-pdf={target}",
    )
    if not target.is_file():
        raise Stop("Chrome 沒有產生 PDF。請更新 Google Chrome，再執行一次。")
    return dom


def take_screenshot(
    chrome: Path, page: Path, target: Path, size: tuple[int, int]
) -> str:
    """把網頁存成 PNG，1px 是 1 個像素。回傳網頁執行完的 HTML。"""
    width, height = size
    dom = _run(
        chrome,
        page,
        target,
        "--hide-scrollbars",
        "--force-device-scale-factor=1",
        "--force-color-profile=srgb",
        f"--window-size={width},{height}",
        "--dump-dom",
        f"--screenshot={target}",
    )
    if not target.is_file():
        raise Stop("Chrome 沒有產生圖片。請更新 Google Chrome，再執行一次。")
    return dom


def _run(chrome: Path, page: Path, target: Path, *options: str) -> str:
    """執行 Chrome，回傳它印出的 HTML。target 是 options 要它產生的檔案。"""
    # Chrome 關掉以後可能還有一小段時間鎖住設定資料夾，所以刪不掉時不當成錯誤。
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        command = [
            str(chrome),
            "--headless=new",
            "--disable-gpu",
            "--disable-extensions",
            "--no-first-run",
            "--no-default-browser-check",
            f"--user-data-dir={profile}",
            *options,
            page.as_uri(),
        ]
        try:
            result = subprocess.run(
                command, capture_output=True, check=False, timeout=TIMEOUT_SECONDS
            )
        except subprocess.TimeoutExpired:
            raise Stop("Chrome 太久沒有回應。請再執行一次。") from None
        except PermissionError:
            raise Stop(BLOCKED_BY_SANDBOX) from None
        except OSError:
            raise Stop(f"不能執行電腦上的 Google Chrome。\n{INSTALL}") from None
    if result.returncode and not (target.is_file() and result.stdout):
        errors = result.stderr.decode("utf-8", "replace")
        if any(words in errors for words in BLOCKED):
            raise Stop(BLOCKED_BY_SANDBOX)
        raise Stop(
            f"Chrome 一打開就關掉了（結束碼 {result.returncode}），可能是被沙箱擋住。\n"
            f"{OUTSIDE}"
        )
    return result.stdout.decode("utf-8", "replace")
