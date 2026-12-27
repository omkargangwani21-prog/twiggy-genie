# External MCP readiness

## Release evidence · 4d54523

The hosted gateway passed 18/18 with 119 tool calls, 23 expected negative responses and zero observed policy violations. Nearest-rank p95 was 1,022.30 ms versus 469.57 ms on 8775a4c. The separate TypeScript client discovered 12 tools, tracked a ₹409 receipt and cancelled it. Inspector verified an empty cart. Local 780eca5 ran 28/28 including controlled expiry checks, with 167 calls and p95 31.34 ms. These timings include transport and vary with load. Successful warm calls do not establish cold readiness. See [deployment evidence](DEPLOYMENT.md).

## Earlier evidence · 402bf6a

Loopback with a controlled clock · 28/28 scenarios, 167 calls, 37 negative responses, 0 observed policy violations, 67.37 ms nearest-rank p95. Four additional isolated HTTP checks passed for shared request keys across identities, exchanged quotes, two concurrent four-request placement bursts and isolation after cancellation.

Hosted gateway · 18/18 scenarios, 119 calls, 23 negative responses, 0 observed policy violations, 917.57 ms nearest-rank p95. The previous hosted run measured 1,500.48 ms p95. Both ran alongside browser tests, so variable network and database load prevent attributing the difference to code. TypeScript discovered 12 tools including all eight required tools, placed a ₹409 order, tracked it and cancelled. Inspector read an empty cart. This subset runs without clock controls. A second local run without the two database suites measured 28/28 scenarios, 167 calls, 37 negative responses, 0 observed policy violations, 76.42 ms nearest-rank p95. The same machine ran the 177ffc3 archive at 78.69 ms p95. The much lower earlier 28.67 ms audit used a different run. These single runs do not establish a persistent speedup. The SDK timings include transport and client handling. They do not isolate database or server processing. Expiry tests use a private test clock on loopback only.

### Claude Desktop · hosted 402bf6a

Two isolated conversations went beyond the original preview. One exercised all 12 tools and cancelled a newly placed test order. In a fresh chat, a customer asked in Hinglish for vegetarian food within ₹300. A ₹456 change was rejected. The customer chose two pav bhaji for ₹228 and approved a new preview. Claude tracked the order to ACCEPTED. A later cancellation was correctly refused at PREPARING. These were simulated food orders using the live service.

Claude also volunteered an unrequested city and unrelated delivery services. Check the profile city, returned menu, total and order status against Twiggy's tool results. The server enforces account and checkout rules but cannot control an external assistant's prose.

For a new assistant connection, sign in to the kitchen, open Preferences → Connect an MCP assistant, create a personal token and use its private authorization field. Ask for an eligible dish, check the item and quantity, request a preview, then explicitly approve the exact total. Re-preview after any edit or expiry. Verify tracking and revoke the token in Preferences after testing.

## Public verification · 27 December 2026

The public Worker and Render `0a3969a` passed 18/18 scenarios with the Python SDK and raw JSON-RPC. The run recorded 119 calls, 23 expected errors, p95 401.18 ms per tool call and zero observed policy violations. The independent TypeScript SDK discovered 12 tools, placed a ₹409 simulated order, tracked it and cancelled it. Inspector returned an authenticated empty cart. A separate ₹272 receipt and its bearer survived deployment from `8b4c291` to `0a3969a`. These warm checks do not establish cold-start reliability.

## Connect a personal assistant

1. Sign in to the kitchen and open **Preferences → Connect an MCP assistant**. Use the Streamable HTTP URL shown there.
2. Create a personal token only for a trusted client. Use **Copy token and hide**. Paste it into the client’s private bearer credential field. If the client uses a custom request header, use `Authorization` with value `Bearer <token>`. Never send a token in a prompt, URL or screenshot. Clear your clipboard afterwards.
3. Start with “Show my cart.” This identity shares your web bag and can perform simulated purchases. Review the quote and require your assistant to obtain explicit approval before placement.
4. Reopen Preferences to inspect expiry and revoke access. Refresh after any interrupted operation. Closing the section hides the secret but does not revoke it. If you lose a token, revoke that entry and create another.

Evaluator clients should use the isolated profile flow below. Personal credentials are never required for evaluation.

The release matrix through Worker `e167ac00` and Render `15afc31` passed 18/18 with the Python SDK and raw JSON-RPC. The 119 calls included 23 expected errors, p95 tool latency of 791 ms and zero observed policy violations. Use the command below with the official ZIP configured and a fresh report path. It creates isolated test accounts and simulated orders.

```powershell
python -m scripts.mcp_evaluator https://twiggy-genie-evaluator.omkargangwani067.workers.dev --web-origin https://twiggy-genie-ua67.onrender.com --dataset $env:TWIGGY_DATASET --report reports/release-check.json
```

After 972 seconds without client traffic on `15afc31`, the first gateway token POST returned valid JSON in 33.160 s. Authenticated initialization took 0.224 s and cart lookup 1.241 s (34.627 s total). Render logs showed only platform health checks during the quiet interval. The preceding `936e733` measurement took 33.712 s for the token under the same interval. These are individual observations, with no established organizer deadline for the response.

On an earlier release the public Worker `e167ac00` and Render application `497d38a` passed 18/18 scenarios with explicit web and MCP origins. The Python SDK and raw JSON-RPC run recorded 119 tool calls, 23 expected rejections, zero observed policy violations and 867 ms p95 tool latency. The initial single-origin run passed 17/18 because the gateway returned 404 for browser signup. A separate cold probe after 970 seconds idle returned a valid token in 40.22 seconds and completed MCP initialization and cart lookup in 42.56 seconds. Organizer timeout and redirect acceptance remain unconfirmed.

On 24 December 2026, the public HTTPS run on Render revision `6ee73ee` passed 18/18 scenarios using the Python SDK and raw JSON-RPC. Across 119 tool calls, 23 expected rejections were observed, with zero detected policy violations and a tool latency p95 of 1.34 seconds. The same evaluator token and receipt survived deployment. This was a warm run. The earlier 34.92-second cold probe measured `98b4e9b`.

The signed-in Round 2 brief confirms that `POST /api/eval/token` accepts a JSON profile with `diet` (`veg`, `jain`, `eggetarian`, or `nonveg`), `allergens`, `city` and a rupee `budget`. Each request creates a fresh user and returns `{"token":"…"}` for bearer authentication on `/mcp`. It lists the eight mandatory tools covered below and requires an unexpired preview confirmation for placement. The inspected brief did not specify a first-request timeout. Keep hosted cold-start measurements provisional until the timeout is available. See the [entrant dashboard](https://indiaaiopen.acciojob.com/aiopen/).

Twiggy Genie supports independent assistants over Streamable HTTP at `/mcp`. The application uses the same commerce service for MCP and Genie. An evaluator can order with inference off. The [40-profile sample evaluation](EVALUATION.md) measures the local web agent separately.

The signed-in brief and official catalogue README inform this matrix. The supplemental `find_dishes` tool accepts an optional `restaurant_id` on builds containing the venue filter. Use `exclude_restaurant_id` when a customer explicitly requests another venue. The exclusion applies before ranking, counting and calculating budget gaps. Check `tools/list` first. A closed venue or one outside the user's city produces an explicit rejection. No eligible result at a requested venue leaves the cart unchanged.

### First connection

The interactive `python -m scripts.mcp_smoke <origin>` client makes one readiness GET with a 90-second client timeout and checks the exact JSON before its order tests. It performs simulated writes. For an unprimed evaluator measurement instead run `python -m scripts.mcp_availability <origin> --report reports/new-observation.json` after inactivity, without opening the app first. This sends the token POST first, records the response type and routing signals, and validates MCP initialization and the fresh cart on success. Neither tool runs periodically.

On 24 December the public Free service returned an HTML 502 on a token retry after shutdown. A later readiness GET succeeded in 33.58 seconds and a subsequent token, initialize and cart check took 1.94 seconds in total. A successful interactive check does not establish automatic evaluator readiness. No organizer timeout or retry guarantee was found.

| Requirement | Contract and verification |
|---|---|
| Evaluator token | Unauthenticated JSON `POST /api/eval/token`. Required `city`, `diet`, `allergens`. Optional nullable `budget` in rupees, up to two fractional digits. HTTP 200 with exactly `{"token":"…"}`, `Cache-Control: no-store`, a fresh isolated identity and 24-hour lifetime. TCP matrix covers all six cities, four diets, seven canonical allergen labels, null, omitted, zero and decimal budgets. Invalid profile and client-supplied owner fields are rejected. |
| Remote transport | Stateless Streamable HTTP and JSON responses. Bearer on every request. POST initialize, notification and requests on the same exact URL. Authenticated GET and DELETE return 405. Explicit origins are allowlisted. Independent Python SDK and raw JSON-RPC verify the route, negotiation and auth over TCP. |
| Eight tools | The independent matrix checks the eight required names and parameter sets in the saved contract, input/output schemas, success and error envelopes, and matching structured and text payloads. The server also publishes three cart edits and `find_dishes`, for 12 tools total. |
| Isolation | Identical eval profile issuance still creates separate carts. A foreign bearer cannot place a preview, read an order or cancel it. Token digest, ownership and expiry are checked each request. |
| Confirmation | Cart mutations invalidate a quote. Controlled time exercises the 300-second quote expiry and 120-second second approval expiry. Dynamic menu selection tests exactly ₹2,000 and a total above it. Existing database fixtures exercise ₹1,999.99 and ₹2,000.01. |
| Idempotency | Retry a matching add with the same `request_id`. Reject reuse with different arguments. Six simultaneous placements of a single valid quote return the same receipt. Existing regression tests also verify the persisted order count. |
| Restrictions | Dataset-derived candidates cover Jain, vegetarian, egg and non-vegetarian ordering, dairy and other listed exclusions, invalid budget, closed restaurants and wrong-city access. Descriptions are omitted from client-facing search/menu schemas. The TCP suite verifies untrusted catalogue content stays out of Pune menus, rejects invented approval IDs, and rejects an identity override as invalid tool input. Existing tests check all seeded instruction-bearing descriptions. |
| Discovery and tracking | Filter by dish, cuisine, rating, maximum price, spice and ETA. Preserve original IDs. Compute preparation plus rounded-up great-circle travel at 20 km/h to the city centroid, verified against a separate formula. Track five accelerated stages and stop cancellation at preparation. |
| Personal bearer | Sign in on HTTPS. POST `/api/auth/mcp-tokens` with same-origin session cookies and the returned CSRF header. Copy the bearer from the 201 response into an external client's secret settings. GET lists expiry and revocation ID only. DELETE by ID with CSRF revokes subsequent requests. TCP test verifies cross-user denial and revocation. Local cleartext fixture checks Secure cookie attributes and forwards fixture cookies explicitly to test the authenticated routes. |

## Client onboarding

In an MCP client that supports custom headers, select **Streamable HTTP**, enter `https://<host>/mcp`, and set `Authorization` to `Bearer <token>`. Use the evaluator bearer for a fresh, isolated test or a personal bearer to use your signed-in cart and profile. Keep the bearer in the client's secret storage. Mint another after expiration. If a client supports only OAuth or legacy SSE, use a compatible client for this API. There is no native token management or copy-and-connect screen in Genie. The personal API and the external-client settings are the current onboarding path.

The client must display the exact quote and obtain the customer's approval before calling `place_order`. Above ₹2,000 it must show the returned total and ask again before sending the second ID. The server can verify ownership, expiry and binding of approvals to the quote. It has no direct evidence of the customer's interaction with the external assistant. The test evaluator uses scripted approvals for simulated orders.

## Repeatable endpoint verification

Run on a fresh disposable server backed by the verified dataset. The test suite creates isolated identities and simulated orders. For a hosted smoke test only use a staging origin with permission.

```powershell
python -X utf8 -m scripts.mcp_evaluator https://<staging-host> --dataset $env:TWIGGY_DATASET --report reports/mcp-staging.json
```

For the optional evaluator gateway, supply the trusted application origin separately with `--web-origin https://<application-host>`. The gateway accepts the evaluator token POST and MCP requests. Its homepage redirects to the application. Browser signup, CSRF checks and personal token management use the application origin. The test uses the issued personal bearer through the gateway and checks revocation there. Only pair origins you control and trust because the gateway receives the bearer. The default uses one origin for both roles.

The local test server `tests/mcp_http_server.py` reads a clock file set by `TWIGGY_TEST_CLOCK`. Use a fresh temporary database and a loopback-only Uvicorn process for clock-based cases. Give the same clock file to the script with `--clock`. There is no clock endpoint. It exercises exact time boundaries without sleeping. Reports contain latency, error codes and outcomes, without bearer or confirmation values. Python and web framework tests remain separate from the TCP report.

The milestone run passed 20/20 scenarios with MCP revision 2025-11-25 and zero observed policy violations. It recorded 131 tool calls, including 27 expected rejections. Mean and p95 tool latency were 35 and 90 ms. Mean and p95 scenario latency were 526 and 1,004 ms including token issuance and negotiation. These are loopback SQLite measurements. A separate TypeScript SDK 1.32.3 client negotiated all 12 tools, found an eligible dish in Chennai, and completed a ₹409 simulated order, tracking and cancellation. No new PostgreSQL or public HTTPS evidence was collected in this milestone.

## Permanent deployment through 31 January

**Deployed stack** is one Render Free Docker web service for the existing FastAPI and Vite image, with an independently scoped Neon Free PostgreSQL database. Render's ephemeral filesystem rules out SQLite there. Its free PostgreSQL has a 30-day expiry, so it is unsuitable for the full availability window. Free Render sleeps after 15 minutes and documents about one minute to wake. Free Neon compute sleeps after five minutes, with persistent storage. Free limits and cold starts mean the deployed stack still needs confirmed evaluator timing and URL compatibility before it can serve as the permanent evaluation endpoint. [Render free limits](https://render.com/docs/free) · [Neon plan limits](https://neon.com/docs/introduction/plans)

1. Connect a Render account to a private source repository scoped to Twiggy Genie, or use a separately authorized private image source supported by the host. Connect or create an isolated Neon Free project with direct TLS PostgreSQL access. Verify the consoles show Free and verify that reaching a limit suspends service without charging the account. Keep the repository private until release is separately approved.
2. Choose the closest common regions. Use a dedicated application database role, a separate migration credential when practical, and a PostgreSQL TLS URL in `TWIGGY_DATABASE_URL`. Run migrations and the official checksum-verified seed once from an authorized operator machine using the prepared image or pinned local dependencies. Compare counts, verify `/readyz`, and store an encrypted dump outside the ephemeral application service. Do not add the ZIP to the repository until redistribution is confirmed.
3. Deploy the exact tested commit as one Free Docker service with `TWIGGY_INFERENCE=off`, host-provided `PORT`, public hostname in `TWIGGY_ALLOWED_HOSTS`, and exact HTTPS origin in `TWIGGY_ALLOWED_ORIGINS` and `TWIGGY_WEB_ORIGINS`. Configure a readiness check at `/readyz`. Preserve the Host header. Only use forwarded client IPs from a verified proxy configuration. Watch for another service sharing the workspace hour allowance and check the seed database size and quota headroom.
4. From outside the host, run the Python TCP matrix and test Inspector using a newly issued evaluator bearer. After at least 16 minutes with no traffic, time first token issuance and MCP initialization against the actual evaluator timeout. Confirm the proxy returns usable JSON after wake. Repeat after a service restart and verify a previously committed receipt remains readable. If the evaluator cannot tolerate a cold first request, this free stack fails the readiness gate until an alternative passes it.
5. Track externally observed reachability, quota, and cold-start latency through 31 January. Review provider logs and quota dashboards without scheduled wake-ups. Record a manual recovery owner, pause/suspension response and migration/restore steps. Prune expired evaluator identities periodically using the management command from an authorized operator environment. Preserve the stable public URL across redeploys. Free plans offer no uptime guarantee. Avoid describing a tunnel or a successful warm test as permanent availability.

Supabase Free is a possible database fallback with a separate account connection. Low activity can pause it, and restoration needs an operator. It does not remove Render's cold startup. [Supabase project pausing](https://supabase.com/docs/guides/platform/free-project-pausing)

## Reproduce the expanded local matrix

Use a fresh development shell with the repository dependencies installed. Reserve port 8734 and set `TWIGGY_DATASET` to the official ZIP outside Git. Use a new temporary directory for each run. This fixture is local only. The following example uses PowerShell.

```powershell
$run = New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString()))
$env:TWIGGY_DATABASE_URL = "sqlite:///" + $run.FullName.Replace("\", "/") + "/test.db"
$env:TWIGGY_TEST_CLOCK = Join-Path $run.FullName "clock"
[IO.File]::WriteAllText($env:TWIGGY_TEST_CLOCK, [DateTimeOffset]::UtcNow.ToUnixTimeSeconds().ToString())
$env:TWIGGY_INFERENCE = "off"
$env:TWIGGY_WEB_ORIGINS = "http://127.0.0.1:8734"
$env:PORT = "8734"
python -m backend.app migrate
python -m backend.app seed --dataset $env:TWIGGY_DATASET
Write-Output $run.FullName
python -m uvicorn mcp_http_server:app --app-dir tests --host 127.0.0.1 --port 8734 --no-access-log
```

In a second development shell set `TWIGGY_DATASET` to the same ZIP and `$runPath` to the printed folder. Stop the fixture with Ctrl+C when finished.

```powershell
python -m scripts.mcp_evaluator http://127.0.0.1:8734 --dataset $env:TWIGGY_DATASET --clock (Join-Path $runPath "clock") --report (Join-Path $runPath "result.json")
```

On 26 December the expanded fixture passed 28/28 with 167 calls, 37 expected errors, p95 78.72 ms per call and zero observed policy violations. This includes both time-bound scenarios and eight additional checks covering Jain, peanut and multiple exclusions, quantity budgets, mixed restaurants, pagination, swapped approvals with receipt replay, and a ₹2,001 quote. Prices and eligible venues come from the supplied catalogue.

With real time on local Docker HTTPS and TLS PostgreSQL, the 18 standard cases passed with 119 calls, 23 expected errors, p95 378.57 ms and zero observed violations. Separate probes issued tokens, initialized MCP and read empty carts before and after a database restart. These probes used different identities. Neither result measures public cold starts.
