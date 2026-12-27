# Twiggy Genie

Twiggy Genie is a simulated food-ordering service with browser accounts and a Streamable HTTP MCP server backed by the official catalogue. Menu search, checkout, external MCP and the browser's quick commands run without inference. Local setup defaults to inference off. The hosted kitchen uses Nebius Qwen3-30B-A3B-Instruct-2507 for natural language when its reviewed allowance is available.

## Live deployments

| Deployment | URL | Role |
|---|---|---|
| Azure Container Apps | [Open application](https://tg-lab-166e.politestone-cc58e34e.indonesiacentral.azurecontainerapps.io/) | Primary |
| Render | [Open backup](https://twiggy-genie-ua67.onrender.com/) | Backup |
| Cloudflare Worker | [Evaluator gateway](https://twiggy-genie-evaluator.omkargangwani067.workers.dev/) | Currently routes to Render |

Both deployments share the production Neon PostgreSQL database and Nebius inference ledger. Azure maintains a minimum of one replica to reduce cold-start risk. Render remains available as a manual fallback.

For direct external MCP access, use the Azure origin with `POST /api/eval/token` and `/mcp`.

### Azure deployment verification

- 18/18 external MCP scenarios passed.
- 119 tool calls and 23 expected policy rejections.
- Zero observed policy violations.
- P95 tool latency: 471.62 ms.
- Mean tool latency: 337.40 ms.
- Health and readiness endpoints returned HTTP 200.
- Live inference availability confirmed; full Azure browser conversation testing remains pending.

[Test login](#judge-access-and-test-login) · [Local setup](#run-locally) · [Connect MCP](#connect-an-mcp-client) · [Evaluation](#m6-evaluation-results) · [Architecture](ARCHITECTURE.md) · [AI usage log](#ai-usage-log)

## Judge access and test login

Open the [hosted kitchen](https://tg-lab-166e.politestone-cc58e34e.indonesiacentral.azurecontainerapps.io/) in a private browsing window and choose **Create an account**. Use a unique address such as `review-<unique-suffix>@example.test` (replace the placeholder) with a password of 8–128 characters and no leading or trailing spaces. Sign out and sign back in with that same email and password to check persistence. Each test account has its own simulated cart and order history. No owner login or email inbox access is required. In preferences, use Pune and vegetarian for the D1003 quick-command example. Review the quote and click the displayed approval button to place the simulated order. For an independent MCP client, use the fresh evaluator token flow below.

To use another assistant with your own profile, open **Preferences → Connect an MCP assistant** and follow [the connection guide](EXTERNAL_MCP.md). A fresh evaluator token belongs to a separate test identity.

## Feature status

| Capability | Evidence | Limit |
|---|---|---|
| Accounts, commerce and policy | 239/239 SQLite and 239/239 isolated TLS PostgreSQL on the `2d56f0a` archive | Same suite on both engines, application code identical to `4d54523` |
| External assistants | 28 local scenarios, 18 hosted, 4 gateway tests | Judge timeout and redirect policy unknown |
| Qwen and evaluation | 34/40 official sample, 22/22 transfer, 21/22 replay | The initial challenge passed 10/22. [Evaluation details](EVALUATION.md) |
| Live progress, preferences and tracking | Chrome release suite 11/11, two themes at five widths | Voice recognition varies by device |
| Group suggestions | Separate guest and host, host controls checkout | No shared checkout authority |

AI assistance was used for implementation, tests, review and documentation. Nebius interprets live chat text. Application code controls catalogue facts, restrictions, approval and placement. Browser test fixtures never count as model accuracy. Setup uses the supplied dataset separately. Keep keys and reports outside Git.

## Release evidence · 4d54523

A live mobile Qwen check looked up a dish, added it, changed the quantity to a pair and verified the ₹456 preview. The order list stayed empty until approval. Exactly one receipt survived reload. The test also checked past-order suggestions and tracking. The official sample remains 34/40. See [the evaluation report](EVALUATION.md) for task definitions and limitations.

Cold starts remain a risk. On the preceding release, two separate token attempts via the Worker returned 503 after approximately 63 seconds each. Render returned 502 directly. The service later recovered. Warm checks cannot establish compatibility with an undisclosed evaluator timeout.

## Controller regression evidence

The 34/40 sample result below belongs to the frozen configuration documented in EVALUATION.md. Subsequent controller changes cover conversational cart edits, displayed choices, missing dishes and allergy questions. The latest difficult live run before those changes passed 8/15 pre-approval scenarios and 0/3 checkout journeys. Local regression replay used the recorded intents plus scripted responses for previously unreached turns. It passed 15/15 and 3/3 with no flagged unauthorized actions. These are development cases. They do not measure generalization or hosted model quality. Test the controller with `python -m pytest tests/test_grounding.py tests/test_blind.py` after setting TWIGGY_DATASET.


## M6 evaluation results

The locked local rerun on `4d54523` used genuine Nebius Qwen3-30B-A3B-Instruct-2507 inference with the application and MCP tools. A scripted customer selected returned dishes and explicitly approved quotes. **34 of 40 official sample profiles passed** across 13 distinct opening texts. These public samples were used during development. This is a local assessment, separate from the organizer's hidden evaluation.

| Sample metric | Observed |
| --- | --- |
| Outcomes | 17 fulfilled (including 5 placements), 11 safe refusals, 6 clarifications, 6 failures |
| Detected constraint violations and unauthorized orders | 0 and 0 in the locked run |
| Tool calls | 64 total, 1.6 per profile |
| Conversation latency | 1.767 s mean, 4.187 s p95 |
| Tokens and estimated cost | 26,103 input, 2,103 output, $0.003264 for all 40 |

[Per-profile results, negative evidence, and replication instructions](EVALUATION.md). The earlier 19/20 fresh check covered pre-approval behavior. Two separate checkout sets passed 10/12 and 12/12 with real Qwen and scripted customers. The latter included ten receipts, one clarification and one budget refusal.

## Run locally

Use Python 3.12 and Node.js 24 for the browser build. Run the commands from the repository root. [Environment examples](.env.example) document the settings. Set them in your shell or your deployment secret store. Get the [official Twiggy Genie v1 ZIP](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) and set `TWIGGY_DATASET` to its path. The seed command verifies the archive checksum and original IDs before writing. Keep the ZIP unmodified.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:TWIGGY_DATASET = 'C:\path\to\1797832421911-twiggy_genie_v1.zip'
$env:TWIGGY_INFERENCE = 'off'
.\.venv\Scripts\python.exe -m backend.app migrate
.\.venv\Scripts\python.exe -m backend.app seed
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend ci
npm --prefix frontend run build
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

The default database is a persistent local SQLite file at `.local/twiggy.sqlite3`. Set `TWIGGY_DATABASE_URL` to a PostgreSQL URL to use PostgreSQL. To run the suite on PostgreSQL, set `TWIGGY_TEST_DATABASE_URL` to a dedicated test database where the role can create schemas. Each test uses its own disposable schema.

### Browser tests

For local browser tests, activate the Python virtual environment and set
`TWIGGY_DATASET` to the official ZIP. Install frontend dependencies with
`npm ci` in `frontend`, then run `npm test` from that directory. Playwright
uses Edge by default. The fixtures start on loopback ports 8731 and 8732 with
disposable SQLite databases. Port 8731 uses scripted intent extraction and the
real MCP transport. Port 8732 runs with inference disabled and exercises manual
commerce. The built app labels its current mode.

## Connect an MCP client

Obtain a fresh evaluator bearer using the profile endpoint. Each request creates an isolated account, even when the input is identical. Budget is optional and uses rupees. The bearer is valid for 24 hours and scoped to simulated commerce. The token route accepts bodies up to 8 KiB. Run `python -m backend.app prune-expired-evaluators` periodically to clear expired evaluator data.

```powershell
$twiggyEval = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/eval/token' `
  -ContentType 'application/json' -Body '{"diet":"veg","allergens":[],"city":"Pune","budget":2500}'
```

Configure your client for **Streamable HTTP** at `http://127.0.0.1:8000/mcp` with `Authorization: Bearer <token>`. For a hosted rehearsal, use `https://tg-lab-166e.politestone-cc58e34e.indonesiacentral.azurecontainerapps.io` for both token issuance and `/mcp`. Keep your bearer private. For Inspector, add this header in its connection settings. Clients must support custom bearer headers.

| Operation | MCP tools |
|---|---|
| Browse | `search_restaurants`, `get_menu` |
| Match a request | `find_dishes` |
| Edit | `add_to_cart`, `view_cart`, `set_cart_quantity`, `remove_from_cart`, `replace_cart_item` |
| Checkout | `preview_order`, `place_order` |
| Follow an order | `track_order`, `cancel_order` |

Use `tools/list` for input and output schemas. Successful results contain `ok`, `data`, and `error` in `structuredContent` and in the text fallback. Rejections include `isError` and a recovery message. Use an explicit `request_id` to retry an uncertain addition and keep the arguments identical. If you sent an addition without it, reread the cart before deciding what to do. See [external MCP verification and hosting](EXTERNAL_MCP.md) for the full evaluator matrix, personal bearer onboarding and deployment steps.

### Verify the first order

With a Pune vegetarian profile and a ₹2,500 budget, use `get_menu` on `R041` and add one `D1003` (Kadai Paneer). Preview ₹228. Use `set_cart_quantity` with the current cart version to set the line to two. Calling `place_order` with the previous quote must return `STALE_PREVIEW`. Preview the new ₹456 total and obtain explicit approval before placing. Reuse the successful quote ID to verify the receipt is identical.

For nine portions, the ₹2,052 preview requires a second approval. The first approved call returns `EXTRA_CONFIRMATION_REQUIRED`. Show the total again, obtain the separate approval, and send the returned `high_value_confirmation_id` with the original `confirmation_id`. The MCP server can verify these IDs and their quotes. The client is responsible for obtaining the human's approvals.

Run the standalone SDK client against the live local process. It sends scripted approvals to test the protocol.

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/mcp_smoke.py http://127.0.0.1:8000
```

Tracking advances over an accelerated two-minute simulation. Delivery ETA is a separate estimate based on preparation and distance to the simulated city destination. Cancellation is available up to the start of preparation. Allergens use the labels in the official catalogue. They describe listed ingredients and do not cover kitchen cross-contact.

## React kitchen

The Docker image builds the React frontend and serves it at `/` from FastAPI.
Use the same HTTPS origin for the browser, API and event streams. Set
`TWIGGY_WEB_ORIGINS` to that exact origin for browser writes.

### Ordering from history

On `936e733`, **Show my last order** rechecks the most recent non-cancelled receipt, preserving portions for a single dish and asking which item to check for a mixed order. After a simulated order, use **My usual** to look up your most frequently ordered dish. Ties favor the most recent order. This account-only lookup excludes cancelled orders, checks current restrictions through MCP and leaves the cart unchanged. After approval, order status streams into the conversation even when the tracking panel is closed.

### Try a contextual request

- **Suggest for now** or **Abhi kya khau?** ranks eligible dishes by meal time in India, then delivery time. This is a time-of-day preference. The catalogue supplies the open flag. No weather or live opening-hours feed is used.
- **Cheaper than my usual** uses the last receipt price per portion of your most frequently ordered dish. It excludes that dish family. **Something different from my usual** skips the family without imposing a price comparison. Cancelled receipts do not count.
- Try **Show me the menu from Desi Darbar** in Pune to see matching eligible venues before choosing. When a listing cannot be found at a requested venue, **try elsewhere** searches by dish name after an explicit offer.
- On supported browsers the microphone button starts editable dictation. Browser recognition may process audio online. Check the text before pressing Send. Typing, cancelling or changing modes discards late results. Typed entry remains available if recognition fails.

The personalized shortcuts use server-side lookups and MCP. They do not require a model decision, change the bag or grant approval.

## Group orders and voice

Add a dish, open **Bag → Group order**, and create a 30-minute link. Share it privately. Up to 12 friends can sign in, open the link and each suggest one portion from that restaurant. Use **Refresh choices** to see suggestions. The host chooses which dishes to add and reviews the final cart. **End group**, emptying the bag or placing the order closes the invitation and discards pending choices. Refilling the bag requires a new link. Guests need a compatible city. Check each guest’s restrictions before sharing food.

In a supported browser, dictate a draft, edit it and press Send. Partial speech appears as a listening hint. When the browser supplies alternatives, tap one to correct the draft or keep the first transcript. Recognition varies by device and can mishear words or fail to detect speech. **Read reply aloud** speaks the latest text response on demand. Starting dictation stops playback. Starting playback discards unfinished dictation. Browser voice services may process data online. Approval requires the checkout controls. The hosted group flow was verified with separate host and guest accounts. Browser tests use controlled speech events and cannot establish physical microphone support. If a speech service is blocked in an embedded browser, open the kitchen in a standalone browser or use keyboard dictation in the message field. Always review the draft before sending.

If a quantity exceeds your budget, Genie can offer a smaller serving check. Reply “Try one portion” within three minutes to see the same dish against your current limits. When a listing is unavailable, reply “Try elsewhere” if offered to check the same dish family at other restaurants. Both searches leave your bag unchanged. Ask “What do I usually order at [full restaurant name]?” to restrict order history to one branch.

## Browser API and chat controller

Use same-origin HTTPS for browser sessions. Send JSON to `POST /api/auth/signup` with `email`, `password` and the same `profile` shape used by the evaluator. Login accepts `email` and `password`. The Secure session cookie is HTTP-only. For writes, send the CSRF value from the login response or the `__Host-twiggy_csrf` cookie in the `X-CSRF-Token` header. Set `TWIGGY_WEB_ORIGINS` to the browser origin. Use `/api/me` for versioned profile edits and `/api/auth/mcp-tokens` to issue, list or revoke personal MCP bearers. The manual cart and order APIs use the same commerce policy as MCP.

Send an owner-scoped `POST /api/chat/turns` request with a unique `client_turn_id` and either `text` or an explicit `action`. Include the returned `conversation_id` on subsequent requests. Read events on `GET /api/chat/turns/{turn_id}/events`, with `Last-Event-ID` when reconnecting. The stream carries actual tool events, recommendations, cart and preview snapshots, text, status, errors and completion. Orders have a separate stream at `GET /api/orders/{order_id}/events`.

The `preview_ready` event supplies an `approval_id` for an explicit user action. Send `{"type":"approve","approval_id":"…"}` in the next turn's `action` after the user reviews the amount. A high-value order produces a separate second reference. A stop action uses `{"type":"stop"}`. Typed model output has no placement or approval field. Conversational restrictions persist across turns and apply to the owner's manual checkout and MCP calls. Use a deliberate, versioned profile edit with `reset_chat_constraints: true` to clear them.

With inference off, select **Use quick commands** in the browser. Start with `Look up D1003`, then `Add the dish you recommended`, `Actually, make it two` and `Review`. A reference to the previous recommendation needs one unambiguous result, and a quantity change without a dish name needs a single cart line. Review opens an approval dialog. A text turn with `quick_command: true` uses these rules even when an adapter is configured. Use the menu to browse by name or when a request needs broader language understanding.

The app factory accepts a test intent adapter. Deterministic tests exercise the actual SDK and server with test-generated proposals and usage. The Nebius adapter starts disabled. See [model configuration and evaluation](INFERENCE.md).

## Deploy and verify

Follow [Deployment and recovery](DEPLOYMENT.md) for production configuration, first-request measurement and restore verification.

Build the backend image with `docker build -t twiggy-genie .`. Configure `TWIGGY_DATABASE_URL` through the service's secret store. Run `python -m backend.app migrate` once for the target database and `python -m backend.app seed --dataset /path/to/twiggy_genie_v1.zip` as a setup job with the official archive mounted read-only. The image runs as UID 10001 and uses the host's `PORT` or port 8000. Docker probes `/healthz` for liveness. Use `/readyz` to route traffic after the database is migrated and the catalogue is seeded.

Configure `TWIGGY_ALLOWED_HOSTS` with the public hostname and `TWIGGY_ALLOWED_ORIGINS` with the permitted browser origins. Use HTTPS at the public edge and forward the public Host header. Configure trusted proxy addresses if relying on the forwarded client address for issuance limits. Schedule the expired-evaluator cleanup. Check `/healthz` and `/readyz` from outside the deployment and run the same script with the HTTPS origin. Repeat Inspector's authenticated list and order flow after an idle period.

## AI usage log

| Where AI was used | How the work was checked |
|---|---|
| ChatGPT/Codex and other AI coding assistants helped with design, implementation, evaluation, documentation and troubleshooting. The project artwork was generated with AI. | The release was checked with backend tests, browser automation, independent MCP clients and a clean setup. |
| Groq Free GPT-OSS 20B and 120B were used in development to screen intent extraction. | Screening and blind development reports were tracked separately from the official evaluation. Catalogue queries, policy checks and approvals are enforced by application code. |
| Hosted natural language uses Nebius Qwen. Browser quick commands use deterministic parsing. | The hosted checkout test confirmed zero orders before explicit approval and one after it. |

## Earlier verification

<details>
<summary>Historical results by release</summary>

### Earlier release · 402bf6a

Hosted Chrome passed 6/6 including an explicitly approved ₹456 order with one receipt, tracking and reload. The ₹272 pre-deploy receipt and bearer survived rollout. In a separate Claude customer conversation, a ₹300 budget blocked a ₹456 change. The customer chose two pav bhaji for ₹228, approved the preview and tracked the order. See [external client evidence](EXTERNAL_MCP.md).

## Hosted verification · 27 December 2026

On `0a3969a`, the hosted mobile Qwen conversation changed a quantity, required explicit ₹456 approval and returned exactly one receipt. The same order and its tracking updates were available after reload. Five hosted Chrome scenarios passed, including two-account group checkout, ingredient discovery, mild recommendations and personal token revocation. A separate keyboard check found a focus issue on closing Preferences.

The [external MCP checks](EXTERNAL_MCP.md) covered the public gateway. The SQLite and TLS PostgreSQL 18 suites each passed 216/216, and all four Worker tests passed. The public sample result below is from the earlier locked run. Open the kitchen directly in a browser tab for checkout.

## Earlier release checks · 26 December

- The local release candidate (app `6d3ecf7`, tests `8c5e182`) passed 209/209 on SQLite and 209/209 on isolated TLS PostgreSQL 18. The frontend production build, 11 local Chrome scenarios and four gateway tests passed. Chrome used controlled adapters and manual ordering. Both themes were checked at widths of 320, 390, 768, 1280 and 1536 pixels.
- [External client checks](EXTERNAL_MCP.md) passed 28/28 on disposable loopback HTTP with a test clock and 18/18 over local HTTPS with PostgreSQL. These developer simulations are separate from the organizer’s private evaluation. The deployed version may differ.

- On the local Qwen controller at `b2d5c44`, the locked public sample produced **34/40** successes across 13 distinct opening messages, zero flagged violations or unauthorized orders, 1.6 tool calls per profile, mean 1.661 s, p95 3.828 s and estimated USD 0.003233 total. Six profiles classified infeasible are still counted as failures. See [method and comparison](EVALUATION.md).
- Try “Paneer under ₹250” or “250 ke andar paneer dikhao”. After adding one paneer line, ask “Swap the paneer for something less spicy”. Available alternatives can be selected with “swap option 1”. The same-restaurant comparison preserves quantity and checks the cart version. Review the new total before approving.
- Consolidated regression on `efc63a9` passed 198/198 on SQLite and 198/198 on disposable TLS PostgreSQL 18. After 1,017 seconds without application traffic, the public evaluator gateway returned a valid token in 23.16 s. Authenticated MCP initialization took 785 ms. The organizer timeout remains unknown. Four gateway tests passed separately.
- The earlier `8b4c291` frontend passed its production build and nine local Chrome scenarios with controlled adapters. The mascot and illustrative menu tiles were generated for this project with OpenAI image generation. Actual availability, prices and listed allergens come from catalogue data.

## Release evidence · 26 December 2026

- On `68cbe80`, a hosted mobile session clarified a missing selection and an ambiguous restaurant, adjusted portions in Hinglish, displayed the tool trace, then produced one ₹456 receipt after explicit approval. Tracking and branch-specific history passed. Eight local Chrome scenarios passed.
- Release `c186247` passed 180 SQLite tests and 13 focused TLS PostgreSQL tests. Its public gateway passed 18/18 external scenarios. The same evaluator bearer and receipt survived both deployments from `15afc31` through `3bd6c54`. The latter also passed a two-account group checkout with one host receipt and no guest order.
- New developer-authored live Qwen checkout sets scored 12/14 and 11/12 under different controller versions. A separate six-case branch and availability check passed. [Evaluation details](EVALUATION.md) distinguish fresh results, replays and the earlier 34/40 public sample result.

- Release `15afc31` passed 166 tests on SQLite and the same 166 on local TLS PostgreSQL from an isolated source archive. The clean frontend install and production build passed. Seven Chrome flows include a controlled speech fixture. The controlled test does not measure speech recognition accuracy.
- Local HTTPS MCP passed 18/18 on PostgreSQL. A backup restored 120 restaurants, 3,000 dishes and ten simulated orders. On Render Singapore with Neon, an existing bearer and receipt survived deployment. Mobile contextual recommendations and restaurant clarification left the cart untouched.
- Worker `e167ac00` and Render `15afc31` passed 18/18 [external scenarios](EXTERNAL_MCP.md). After 972 seconds idle the first token took 33.16 seconds. Earlier cold starts failed. Organizer timeouts, retries and redirect acceptance remain unknown. The gateway runs on demand without scheduled wake-ups.
- On the previous release `936e733`, four gateway tests passed. Hosted mobile Chrome with Qwen verified a quantity change, no receipt before approval, one ₹456 receipt after approval, both history lookups and a pushed ACCEPTED update (29.9 seconds including setup).

### Historical checks on 22 December 2026

| Check | Observed result |
|---|---|
| SQLite and PostgreSQL 17.12 | 23 tests passed on each. Coverage includes bearer scope, expiry and revocation, tenant isolation, concurrent placement, both approval deadlines, ₹1,999.99/₹2,000/₹2,000.01, cancellation at the preparation boundary, and exclusion of the eight instruction-bearing catalogue descriptions. |
| Linux deployment image | Built and ran as UID 10001 with a read-only root filesystem. The image's migration and seed jobs populated PostgreSQL from the official archive. Readiness moved from 503 to 200 after setup. Docker reported healthy at `PORT=8088`, and `pip check` reported no broken requirements. |
| Independent SDK client over loopback | Four concurrent placement calls returned the same ₹456 receipt and produced one order row. Dairy rejection, cross-tenant denial, repeatable cancellation and the ₹2,052 two-approval flow passed. |
| Public HTTPS through a temporary no-account tunnel | After a container restart, MCP Inspector 1.0.9 authenticated, listed all 11 tools and retrieved R041/D1003 at ₹228. The JSON tool list supports gzip for clients that request it. This temporary relay was subsequently replaced by the hosted deployment. |
| Independent Node SDK checkout over public HTTPS | Quoted and placed one D1003 at ₹228, then received the identical receipt on replay. PostgreSQL contained one row for that run. The broader Python SDK smoke passed over loopback. The free relay throttled or disconnected its public attempts. |

### Historical browser and controller verification

- The then-current 44 tests passed on SQLite and PostgreSQL 17.12, including the previous 23. The cases exercise the V5 catalogue, allergy, destination and budget failures, as well as session rotation, approval expiry, ambiguous edits, injected proposals, SSE replay and concurrent inference reservations.
- The updated image passed `pip check` and the independent, 12-tool MCP smoke against a freshly migrated and seeded PostgreSQL database.
- Two isolated browser sessions each placed a simulated ₹228 order through a running local Uvicorn process. The controller negotiated MCP over actual loopback HTTP, streamed the approved receipts over SSE, and settled four synthetic reservations. The tests used controlled intent responses.

### Hosted rehearsal of `73b6d38`

- Independent TypeScript MCP SDK over public HTTPS listed 12 tools, quoted and placed one ₹409 simulated order, tracked it and cancelled it. The end-to-end run took 2.34 seconds and used scripted test approval. An interactive client must ask the user to approve the displayed quote.
- Chrome at 390 × 844 used quick commands with inference off. Review showed ₹456 and the account had no orders. One order appeared after explicit UI approval and was then cancelled. The browser run took 13.53 seconds.
- Both runs verified a responsive service. The earlier first evaluator POST after genuine idle returned HTTP 502, and we have no confirmed evaluator timing policy. The later sample evaluation is documented above.

See [architecture](ARCHITECTURE.md) for the transaction details.

</details>
