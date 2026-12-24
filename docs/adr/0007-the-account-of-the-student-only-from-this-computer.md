# Entries that use the student's account accept only this computer

Status: accepted on 2026-12-20 (VC-370, VC-368). Number 0006 belongs to 我的工具 (VC-333). The details are in `docs/design/this-computer.md`.

A student can show the project to classmates with `uv run app --host 0.0.0.0`. The classmates can use the stage, but the chat, the 網頁提問 and the 連線設定 use the student's account on Agent Builder. So these entries accept only requests from the computer that runs VCStage.

## The decision

- **Each entry accepts only this computer, except a short open list.** The open list has the page frame, the stage, the database, the stage check and the stage events, because classmates need them (ADR 0004). A new entry is closed until someone adds it to the list.
- **The chat, the settings and the 網頁提問 use one check, in `shell/this_computer.py`.** It looks at the source address, the `Host`, the `Origin`, the `Sec-Fetch-Site` and the forwarding headers.
- **The tool port of 我的工具 shares only the function for `Host`.** The function comes out of the guard of the tool port (VC-359), and `this_computer.py` uses it. It looks only at the name in `Host`, so it is never enough on its own.
- **The tool port keeps its own rules.** It listens only on `127.0.0.1`, refuses each request with an `Origin`, and needs the code from the connection note (ADR 0006). The stage server cannot do this: the student's own page is a web page, so it sends an `Origin` and has no code.
- **Another computer sees the stage and one clear sentence in place of the chat.** It does not see an error or the settings. The new entries of ADR 0010 (proposed), such as the list of agents and the 聊天對象, are not in the open list.

## Considered options

- **A check in each route.** Rejected: one forgotten line opens an entry.
- **A password or a code for classmates.** Rejected: the student would share the account after all, and Vans chose "only the computer that opens the project" on 2026-12-20.
- **The chat on a second port that listens only on `127.0.0.1`.** Rejected: the page and the chat would have different origins, and the student would open two addresses.
- **The same rules for the tool port and the stage server.** Rejected: one is for programs with a code, the other is for a browser page.

## Consequences

- The chat does not work from a tablet or another computer, also not for the teacher. Vans accepted this on 2026-12-20.
- The student also needs `http://127.0.0.1:<port>/` or `http://localhost:<port>/`. The network address of the same computer shows the page for classmates.
- `this_computer.py` must not import the `mcp` package. The stage must open when the tool part cannot start (ADR 0006).
