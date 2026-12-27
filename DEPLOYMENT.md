# Deployment and recovery

## Release evidence · 4d54523

The frozen application is 4d54523. Retain 8775a4c as the rollback revision. No new schema or provider is required. Build the tracked archive, use the existing secrets, check readiness JSON and live capabilities, then check one pre-release receipt using the same bearer. On failure revert application code without restoring an older financial ledger. The Worker remains a separate routing layer. Warm release checks passed on the existing origin in 58.110 s including rollout and persistence checks. On 402bf6a, across three mobile turns the local progress indicator appeared after 30, 26 and 15 ms. First visible tool activity took 2,976, 1,833 and 1,818 ms, measured by browser polling. The trace follows real tool events, so a visible spinner is not proof of subsecond tool execution. Cold starts, first-request timeout and redirect acceptance are separate gates.

On 8775a4c, both the initial Worker token POST and a later recovery attempt returned 503 at the readiness stage (62.913 and 62.877 seconds). A separate direct token POST received a Render routing 502 in 505 ms. The service was unsuspended and recovered before rollout. Check upstream routing and Render startup logs before investigating token validation. Never replay a placement to diagnose availability.

The operator owns the encrypted snapshot, Windows account recovery and checks on deployment, database quota and inference allowance. Before any database cutover rehearse a restore in isolation, check migration, catalogue and order counts, invalidate stale sessions and reconcile every newer reservation and receipt. Never let a backup reset usage or reactivate old approvals. A one-time restore test cannot guarantee continuous coverage.

## Provisioning gate

The deployed topology uses a Render Free Docker web service in Singapore, Neon Free PostgreSQL and a Cloudflare Free evaluator Worker. Browser sessions stay on Render. The Worker only forwards evaluator and MCP traffic and redirects the root. The instructions below describe a fresh installation. Use a private source repository or an authorized private image source. Confirm the workspace, account, plan, billing settings and quotas in the actual consoles first. The production service uses persistent Postgres for every cart and order. Leave inference off until separately authorized.

| Candidate | Relevant tradeoff |
|---|---|
| Render Free + Neon Free | Supports the existing container, managed HTTPS and separate persistent Postgres. Render sleeps after 15 idle minutes and documents about a minute to wake. A workspace without a payment method suspends free services on exhausted bandwidth and disables builds on exhausted pipeline minutes. Render instance hours are shared. Neon sleeps after five idle minutes and enforces project limits, including 100 CU-hours, 1 GB of storage and 5 GB of transfer. No public cold-start evidence yet. [Render limits](https://render.com/docs/free) · [Neon limits](https://neon.com/docs/introduction/plans) |
| Railway Free + Neon Free | Runs the container with a generated public domain and sleeps after 5–10 minutes without outbound traffic. The plan includes a shared monthly resource allowance and a separate new-account Trial path. Consider only if account status, network reachability, hard no-charge behavior and measured first request all qualify. [Railway Free terms](https://docs.railway.com/pricing/free-plan) |
| Koyeb Free + Neon Free | Supports containers and auto-sleep after an hour. Free instances are restricted to Frankfurt or Washington, DC, with 512 MB RAM and 0.1 vCPU. The documented signup flow includes a card hold and a prorated charge for the selected plan. That flow is outside this project's authorization. [Koyeb instance limits](https://www.koyeb.com/docs/reference/instances) · [Koyeb billing](https://www.koyeb.com/docs/faqs/pricing) |
| Oracle Always Free compute | Could serve the image and persistent database without an ordinary per-request startup. Requires available home-region capacity and ongoing OS, TLS, firewall and database operations. Idle instances can be reclaimed. Reserve as an option only if an eligible account and operator already exist. [Oracle Always Free terms](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) |

Choose the closest available app and database regions in the actual accounts. Check network latency from the evaluator region if known. Start with one app process and the existing bounded SQLAlchemy connection pool and pre-ping. Use a direct TLS URL for migrations, backups and restore. Use pooled runtime connections only if measured concurrency or reconnect pressure warrants it, then rerun checkout races and idle/reconnect tests. [Neon connection methods](https://neon.com/docs/connect/choose-connection)

Render's free PostgreSQL expires after 30 days. Do not keep persistent state on its ephemeral web filesystem. Free tiers offer no uptime SLA. If the first request after idle exceeds the confirmed evaluation budget, reject this configuration for evaluator use and qualify an eligible alternate on the same checklist.

## Prepare and deploy

1. Record the exact commit and Docker image. Build from the child repository root. The official dataset archive is intentionally outside the image and source checkout. Use the checksum-verified archive on an authorized operator computer. Confirm competition terms before uploading or redistributing it.
2. Create only the approved database and web service. Use an application role scoped to the application database and keep migration privileges separate when practical. Run `python -m backend.app migrate` and then `python -m backend.app seed --dataset /path/to/official.zip` against the direct database endpoint. Use the secret store and keep the credentials out of reports. Confirm 120 restaurants and 3,000 dishes and validate that seeding a second time retains those counts.
3. Set `TWIGGY_ENV=production`, `TWIGGY_INFERENCE=off`, `TWIGGY_DATABASE_URL` with PostgreSQL and `sslmode=verify-full`, and the provider's trusted CA configuration, for example `sslrootcert=system` with an appropriate libpq version. Set `TWIGGY_WEB_ORIGINS` and `TWIGGY_ALLOWED_ORIGINS` to the exact public HTTPS origin. Allow its hostname plus `127.0.0.1:*` in `TWIGGY_ALLOWED_HOSTS` so the Genie agent can reach MCP inside the service. Preserve the public Host header at the edge. Use verified proxy addresses for forwarded client identity. Set the host routing check to `/readyz`. The container uses the injected `PORT` and binds to all container interfaces.
4. Liveness at `/healthz` shows the process answers HTTP. Readiness at `/readyz` requires the current Alembic revision, catalogue counts and access to the session table. A production configuration without a verified-host PostgreSQL TLS mode or valid origin allowlists fails startup. The app does not migrate or seed during request handling. Keep service replicas on a release compatible with the installed schema during rollout.

If an operator cannot reach the database directly, an authorized initial deployment may run `python -m backend.app bootstrap-catalogue` before starting Uvicorn. Use the direct PostgreSQL URL with verified TLS. The command runs migrations and seed in one locked transaction, fetches the pinned archive into disposable temporary storage only for an empty catalogue, and verifies its checksum before inserts. It refuses a partial catalogue and skips downloads on an already seeded one. Restore the normal Docker command and use an application-scoped credential after initialization.

For the Render CLI, the default container command reads the database URI from the file named in `TWIGGY_DATABASE_URL_FILE`. Configure exactly one credential source. Supply the file as a Render secret, never as a build argument. Set `TWIGGY_ENV=production`, `TWIGGY_INFERENCE=off`, `TWIGGY_BOOTSTRAP_CATALOGUE=1` and health path `/readyz`. Render supplies the hostname, origin and port at runtime. With bootstrap enabled, the server runs the same locked migration and catalogue check in its startup lifecycle, using the application connection pool. A failure stops startup before inference initialization or HTTP traffic. For an existing production service keep its reviewed inference configuration separate from this initial setup. After initialization, switch to an application-scoped credential and remove the bootstrap setting before a subsequent deployment.

The image points `SSL_CERT_FILE` at the Debian CA bundle. The bundled psycopg OpenSSL library searches a separate, absent trust store by default. This setting allows `sslrootcert=system` to use the image's CA roots with `sslmode=verify-full` and hostname verification.

## External evidence

Determine the official evaluator timeout first. On Render Free allow at least 16 minutes without traffic, starting from the most recent request. Do not preflight health or warm the app before the measured call. Run the following from outside the host with a new report path. Set the observation timeout to the confirmed evaluator deadline for the acceptance run. If unavailable, use an explicitly labeled observation limit and keep the result provisional.

```powershell
python -m scripts.mcp_availability https://<host> --timeout 90 --report reports/cold.json
python -m scripts.mcp_availability https://<host> --timeout 90 --report reports/warm.json
python -m scripts.mcp_evaluator https://<host> --dataset $env:TWIGGY_DATASET --report reports/hosted-mcp.json
```

The first probe checks token response shape, no-store, MCP initialization and an isolated empty cart. Its report records stage times and response status without storing the bearer. Repeat cold evidence after a separate idle interval. Run the SDK matrix, TypeScript SDK and MCP Inspector with separate test identities. Verify browser signup, CSRF-protected personal token issuance and revocation, and the persistence of Secure cookies over HTTPS.

### Optional evaluator gateway

On 25 December the first direct token POST on `4cf6cbb` returned HTTP 502 after 970 seconds idle. A separate retry completed in 34.72 seconds. The application had not started by the time of the first failure.

The optional `scripts/evaluator-gateway.mjs` entry point handles only the evaluator token and MCP routes. It redirects the landing page to Render. A token request checks `/readyz` first, with up to six spaced retries on transient gateway errors inside the request deadline. It sends the token POST once after valid readiness. MCP streams pass through directly. There is no scheduled traffic. Run `node --test tests/evaluator-gateway.test.mjs` before deployment.

Use a separate approved HTTPS origin only after confirming that the organizer accepts it. Verify the free plan, host and origin policy, token and MCP compatibility, shared upstream rate limits and end-to-end cold latency before supplying that origin. The 85-second token deadline is an internal limit. The organizer's timeout is unknown. The existing Render URL still has the original cold-start risk.

For paid Nebius production, the private startup log line `Production usage` reports cumulative request count, input and output tokens, settled microdollars and outstanding reservations. Compare the snapshot time with provider reporting before attributing spend. The snapshot includes no user IDs, prompts or credentials.

Create one simulated receipt on an isolated test identity. Keep the bearer and quote ID in memory, arrange an authorized restart without dropping the database, wait for readiness, then reuse the bearer to track the same receipt and compare replay with the original. Check the stable HTTPS origin from another network. Record build commit, environment, wall-clock timing, transport errors, rejects and policy outcomes. Inspect logs for credential exposure. Keep hosted results separate from controlled-clock regression tests.

## Operate through 31 January

- Assign one owner to review host and DB quota notifications and the service logs daily near judging and after deployment changes. Use sparse reachability checks consistent with terms, with no traffic during cold-start experiments. Record distinct signals for network failure, startup timeout, migration or seed problem and app errors.
- If readiness fails, check database status and quota, TLS, app migration revision and seeded counts. Retry safe reads after recovery. Re-read state before retrying an uncertain add, and reuse the original request or confirmation ID if retry is appropriate.
- Record remaining build minutes, workspace service hours, egress, database compute and storage. Investigate when any reaches 75% of the relevant allowance. Quota suspension can last until the next billing window. Avoid new paid capacity or account switching. The following approved service should be identified and tested before relying on a fallback.
- After the initial seed, before migrations and at regular intervals during the availability window, create an encrypted off-host `pg_dump -Fc` using the direct connection, with a same-major or newer client. Restrict access because backups can contain account and order records. Establish a retention period and eliminate backups when the approved window closes.
- Rehearse `pg_restore --exit-on-error` into a fresh disposable database, then check catalogue counts, revision, account isolation and a test receipt. Measure recovery time and the age of the last recoverable state. For rollback, prefer the known-good app image on the existing database if its schema is compatible. For data loss or incompatible migration, restore into a new database and repoint the existing HTTPS service after validation.
