# Check each authorization on the platform, not only the authorization record

Status: accepted.

Step 3 of the settings does not trust `connected` from `GET /identity/oauth/connectable` (Ch.8). `connected: true` only means that an authorization record exists. On 2026-12-07 both tools of Space 2 showed `connected: true`. But neither authorization worked. The vans-mcp refresh token was invalid. 社團預約板 asked for consent again. The platform admin page showed vans-mcp as 異常.

So VCStage checks each tool on the platform each time step 3 loads, and on 重新檢查:

- **MCP Server**: `GET /spaces/{s}/mcp_servers/health?mcp_id=` (Ch.17). The HTTP status is always 200. `healthy` means it works. `metadata.error_type` `CredentialRequired` means there is no usable authorization. `OAuthRefreshError` means the record is there but the token is invalid.
- **API tool**: `POST /spaces/{s}/api_servers/{id}/tools/{tool}/test` (Ch.19) on one GET tool that needs no input. The platform calls the tool with the student's own token. `success: true` does not mean it works: with no usable authorization, `body_preview` has `"error_type": "CredentialRequired"`. `success: false` with no `CredentialRequired` is an upstream error: the authorization works, the tool's server does not.

工具故障 covers this upstream error and an MCP Server that does not answer. For an MCP Server that does not answer, nobody knows if the authorization works, so the text does not say that it works.

Each tool gets one state: 正常 (ok), 未授權 (none), 授權失效 (expired), 工具故障 (broken), or 已授權過 (unknown: the check could not run, so only the record is known). 工具故障 does not block the student: the student tells the teacher.

## Considered options

- **Only `connectable`.** Rejected: this is the bug above.
- **App health** (`GET /apps/{id}/health`, Ch.11). Rejected: the docs say it checks that the agent can start (LLM settings, sub-agents), not the tools. It returned 204 on 2026-12-07, but then no MCP Server was attached to the agent, so that test proves nothing.
- **`api_servers/{id}/health`** (Ch.18). Rejected: the platform skips the probe for OAuth tools (`"Probe skipped — managed SaaS (OAuth2 W1)"`).
- **Learn it from a chat error** after the agent fails. Rejected as the main way: the student finds out too late. It can still be added later.

## Consequences

- The docs say Ch.17 and Ch.19 need Admin. A student account can call both endpoints (tested on 2026-12-07). If the platform closes them, the check returns 403, and the state falls back to the record: 已授權過 with a 重新授權 link.
- The API tool check really calls a tool once each time step 3 loads. Only a GET tool with no input is used. An API with no such tool gets 已授權過.
- Step 3 takes a few seconds longer: the tool test took 0.4 to 2.3 seconds. The checks run in parallel.
- The test on the real server and the prototype of the states are on the branch `prototype/auth-states`.
