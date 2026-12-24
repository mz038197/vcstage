# Check each authorization on the platform, not only the authorization record

Status: accepted.

Step 3 of the settings does not trust `connected` from `GET /identity/oauth/connectable` (Ch.8). `connected: true` only means that an authorization record exists. On 2026-12-07 both tools of Space 2 showed `connected: true`. But neither authorization worked. The vans-mcp refresh token was invalid. 社團預約板 asked for consent again. The platform admin page showed vans-mcp as 異常.

So VCStage checks each tool on the platform when the student has a login and a Space. These are the main times:

- The student opens the 連線設定.
- The 連線設定 is open and step 3 has no result yet, for example after a login there or a new Space.
- The student comes back to VCStage from another tab or window while the 連線設定 is open. While a revoke runs, the page starts no check, unless the Space or the login changes. No check starts when VCStage stayed visible and the focus was in the stage or another page inside VCStage.
- A revoke ended, with success or with an error other than 401, and the Space and the login are still the same.

These are the checks:

- **MCP 工具**: `GET /spaces/{s}/mcp_servers/health?mcp_id=` (Ch.17). The HTTP status is 200 also when the tool does not work. `healthy` means it works. `metadata.error_type` `CredentialRequired` means there is no usable authorization. `OAuthRefreshError` means the record is there but the token is invalid. VCStage handles `MCPAuthenticationError` like `CredentialRequired`: the docs v1.2.2 name it for a server that refuses the authentication. We have no recorded answer with it for an OAuth tool from the real platform.
- **API tool**: `POST /spaces/{s}/api_servers/{id}/tools/{tool}/test` (Ch.19) on one GET tool that needs no input. The platform calls the tool with the student's own token. `success: true` does not mean it works: with no usable authorization, `body_preview` has `"error_type": "CredentialRequired"`. VCStage handles `success: false` with `Status Code: 401` in `body_preview` like `CredentialRequired`. This follows the form of a real answer with `Status Code: 500`. We have no recorded answer with the 401 from the real platform. VCStage handles any other `success: false` with no `CredentialRequired` as an upstream error: the call failed, but nothing shows that the authorization is the cause.

`broken` covers this upstream error, an MCP 工具 that does not answer, and an MCP health error that VCStage does not know. For an MCP 工具 that does not answer, nobody knows if the authorization works, so the text does not say that it works.

Each tool gets one state. The student sees one row for each tool: a light, the name, and usually one button or one short text (VC-498). An `ok` tool with no record has nothing at the right. After a click on 撤銷, the row shows 確定撤銷？ and 取消. The light is a small dot. The green and the red light breathe slowly. The gray light is still and has no glow. When the computer asks for less motion, no light moves. The mouse, the keyboard and a screen reader give the text of the light, so the state is not only a color.

| State | Light | Text of the light | At the right |
|---|---|---|---|
| `none`: no authorization | gray | 還沒連結 | 連結 |
| `ok` | green | 能用 | 撤銷 when there is a record |
| `expired`: the authorization does not work any more | red | 連結失效 | 連結, which revokes first |
| `broken`: the check failed, and nothing shows that the authorization is the cause | red | 無法使用 | the text 無法使用, and no button |
| `unknown`: the check could not run, so only the record is known | gray | 無法確認 | 撤銷 |

連結 on a red `expired` row opens a tab with a short wait text and revokes the old authorization. Then it loads the connect page in that tab. If the revoke fails, the tab closes. If the browser blocks the tab, the student clicks 連結 after the revoke. The API docs do not say if a new authorization replaces a record that does not work. If the student closes the connect page before the consent is complete, the tool has no authorization. Then the student sees the gray light and 連結, if the check gives `none`.

## Considered options

- **Only `connectable`.** Rejected: this is the bug above.
- **App health** (`GET /apps/{id}/health`, Ch.11). Rejected: the docs say it checks that the agent can start (LLM settings, sub-agents), not the tools. It returned 204 on 2026-12-07, but then no MCP 工具 was attached to the agent, so that test proves nothing.
- **`api_servers/{id}/health`** (Ch.18). Rejected: the platform skips the probe for OAuth tools (`"Probe skipped — managed SaaS (OAuth2 W1)"`).
- **Learn it from a chat error** after the agent fails. Rejected as the main way: the student finds out too late. It can still be added later.

## Consequences

- The docs say Ch.17 and Ch.19 need Admin. A student account can call both endpoints (tested on 2026-12-07). If the platform closes them, we expect it to answer the check with 403. Then the state is `unknown` when there is a record, and `none` when there is no record.
- The API tool check really calls a tool once for each check. So it also calls the tool when the student comes back to VCStage, as above. Only a GET tool with no input is used. An API with no such tool gets `unknown` when there is a record.
- Step 3 takes a few seconds longer: the tool test took 0.4 to 2.3 seconds. The checks run in parallel.
