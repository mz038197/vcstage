"""VCStage for the hands-on test: it signs in to Agent Builder by itself with the test account.

    uv run python -m hands_on save           Vans saves the account in the Windows Credential Manager, in a terminal
    uv run python -m hands_on [--port 8790]  start VCStage signed in. It opens no browser
    uv run python -m hands_on browser [--port 8790]  a clean Chrome signed in to the platform, with VCStage in a second tab,
                                             for 「連結」. Start VCStage first, with the same port. Close its window to end

An agent never runs the first one. The password is only in the Credential Manager and, for a moment, in the memory:
not in a file, not in a log and not in the command. The token of the platform is only in the memory.
Students do not get this folder, and they sign in as before.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from hands_on import browser, credential
from shell import page_question_cleanup, server
from shell.mitac import MitacClient, MitacError
from shell.platform_errors import CHECK_SPACE

TEST_SPACE = "Vans測試"
SAVE = "uv run python -m hands_on save"


class Words(argparse.ArgumentParser):
    def error(self, message: str):
        """Without the message of argparse: it repeats the wrong word, and that word can be a password."""
        raise SystemExit("指令不對。密碼不要寫在指令裡。\n" + self.format_usage())


def main(words: list[str]) -> None:
    parser = Words(prog="python -m hands_on", description="實測用：VCStage 用測試帳號自己登入")
    parser.add_argument("action", nargs="?", choices=["start", "save", "browser"], default="start")
    parser.add_argument("--port", type=int, default=server.DEFAULT_PORT)
    args = parser.parse_args(words)
    if args.action == "save":
        save()
        return
    if args.action == "browser":
        open_browser(args.port)
        return
    sign_in()
    sys.argv[1:] = ["--no-browser", "--port", str(args.port)]
    server.main()


def save() -> None:
    base_url = input("平台網址（http:// 開頭）：").strip().rstrip("/")
    email = input("測試帳號的 Email：").strip()
    password = getpass.getpass("密碼（打字時不會顯示）：")
    if not base_url.startswith(("http://", "https://")) or not email or not password:
        raise SystemExit("沒有存。網址要用 http:// 或 https:// 開頭，Email 和密碼不能空白。")
    credential.save(credential.Account(base_url, email, password))
    print("存好了。以後改密碼時，再執行一次這個指令。")


def open_browser(port: int) -> None:
    account = saved_account()
    address = f"http://127.0.0.1:{port}/"
    try:
        browser.check_vcstage(account, address)
        client = sign_in_once(account)   # it stops here when the account can enter another Space
        with browser.signed_in(account, client.token, address) as chrome:
            print("Chrome 打開了，登入的是測試帳號。測完請關掉這個視窗。", flush=True)
            chrome.wait()
    except browser.BrowserError as error:
        raise SystemExit(f"停止：{error}") from None
    print("Chrome 關了，它的登入資料也刪掉了。")


def sign_in() -> None:
    account = saved_account()
    client = sign_in_once(account)
    # As server.login does, but this account does not go into .env: the one of somebody else can be there.
    os.environ.update(MITAC_BASE_URL=account.base_url, MITAC_EMAIL=account.email)
    server.STATE.client = client
    page_question_cleanup.start(client, server.apps_of_project)


def saved_account() -> credential.Account:
    if server.MOCK:
        raise SystemExit("現在是模擬模式。請先拿掉 MITAC_MOCK，再試一次。")
    account = credential.read()
    if account is None:
        raise SystemExit(f"還沒有存測試帳號。請 Vans 在終端機執行：{SAVE}")
    return account


def sign_in_once(account: credential.Account) -> MitacClient:
    """Sign in one time, and stop when the account can enter another Space than the test Space."""
    client = MitacClient(account.base_url)
    try:
        client.login(account.email, account.password)
        # not list_spaces(): it does not say when the platform has more Spaces than it lists
        listed, more = client._read_page("/api/v1/spaces", "spaces", CHECK_SPACE, "平台回傳的清單格式不對。")
    except MitacError as error:
        raise SystemExit(f"測試帳號沒有登入：{error}") from None
    spaces = [space["name"] for space in listed]
    if more or spaces != [TEST_SPACE]:
        rest = "，還有沒列出的" if more else ""
        raise SystemExit(f"停止：測試帳號要只能進「{TEST_SPACE}」，現在看到 {len(spaces)} 個{rest}：{'、'.join(spaces)}")
    return client


if __name__ == "__main__":
    main(sys.argv[1:])
