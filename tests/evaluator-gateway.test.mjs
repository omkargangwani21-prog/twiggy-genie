import test from "node:test";
import assert from "node:assert/strict";
import {handle} from "../scripts/evaluator-gateway.mjs";

const request = (path, body = "{}") => new Request("https://example.test" + path, {
  method: "POST", body, headers: {authorization: "Bearer fixture", cookie: "private=1",
    "content-type": "application/json", "mcp-protocol-version": "2025-11-25"},
});

test("cold readiness can recover without repeating token issuance", async () => {
  const calls = [];
  const pauses = [];
  const response = await handle(request("/api/eval/token"), async (url, init) => {
    calls.push(new URL(url).pathname);
    if (url.endsWith("/readyz")) assert.equal(init.cache, "no-store");
    if (calls.length <= 2) return new Response("starting", {status: 502});
    if (calls.length === 3) return Response.json({status: "ready"});
    assert.equal(init.headers.has("authorization"), false);
    assert.equal(init.headers.has("cookie"), false);
    assert.equal(await new Response(init.body).text(), "{}");
    return Response.json({token: "fixture"}, {headers: {"cache-control": "no-store"}});
  }, ms => pauses.push(ms));
  assert.deepEqual(pauses, [2000, 5000]);
  assert.deepEqual(calls, ["/readyz", "/readyz", "/readyz", "/api/eval/token"]);
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.equal((await response.json()).token, "fixture");
});

test("exhausted readiness reports the upstream status without issuing a token", async () => {
  const response = await handle(request("/api/eval/token"), async url => {
    assert.equal(new URL(url).pathname, "/readyz");
    return new Response("unavailable", {status: 502});
  }, async () => {});
  assert.equal(response.status, 503);
  assert.equal(response.headers.get("x-gateway-stage"), "readiness-502");
});

test("HTML readiness and ambiguous POST failures never cause replay", async () => {
  let calls = 0;
  const token = () => request("/api/eval/token");
  assert.equal((await handle(token(), async () => new Response("loading"))).status, 503);
  const result = await handle(token(), async () => {
    if (++calls === 1) return Response.json({status: "ready"});
    throw new Error("connection closed");
  });
  assert.equal(result.status, 503);
  assert.equal(calls, 2);
});

test("MCP forwards bearer and streams once, without cookies or retries", async () => {
  let calls = 0;
  const stream = new Response("data: event\n\n", {headers: {"content-type": "text/event-stream"}});
  const response = await handle(request("/mcp"), async (url, init) => {
    calls++;
    assert.equal(new URL(url).pathname, "/mcp");
    assert.equal(init.headers.get("authorization"), "Bearer fixture");
    assert.equal(init.headers.get("mcp-protocol-version"), "2025-11-25");
    assert.equal(init.headers.has("cookie"), false);
    return stream;
  });
  assert.equal(response, stream);
  assert.equal(calls, 1);
  assert.equal((await handle(request("/api/orders"))).status, 404);
});

test("landing checks only readiness, strips credentials and bounds browser retries", async () => {
  const visit = path => new Request("https://example.test/" + path, {headers: {cookie: "test", authorization: "Bearer fixture"}});
  let calls = 0;
  const probe = async (url, init) => {
    calls++;
    assert.equal(new URL(url).pathname, "/readyz");
    assert.deepEqual(init.headers, {Accept: "application/json"});
    return new Response("starting", {status: 502});
  };
  const first = await handle(visit(""), probe);
  assert.equal(first.status, 503);
  assert.match(await first.text(), /url=\/\?check=1"/);
  assert.doesNotMatch(await (await handle(visit("?check=12"), probe)).text(), /http-equiv/);
  assert.equal((await handle(visit("?check=99"), probe)).status, 404);
  assert.equal(calls, 2);
  const ok = await handle(visit("?check=2"), async () => Response.json({status:"ready"}));
  assert.equal(ok.status, 302);
  assert.equal(ok.headers.get("location"), "https://twiggy-genie-ua67.onrender.com/");
  assert.equal((await handle(visit(""), async () => new Response("HTML"))).status, 503);
});
