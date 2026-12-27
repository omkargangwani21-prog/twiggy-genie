// Optional Workers entry point. Only a real evaluator request triggers readiness.
const origin = "https://twiggy-genie-ua67.onrender.com";
const unavailable = (stage) => Response.json({detail: "Service unavailable"}, {
  status: 503, headers: {"Cache-Control": "no-store", "Retry-After": "15", "X-Gateway-Stage": stage},
});

async function ready(send, signal, pause) {
  // Render sometimes rejects multiple requests before the instance starts.
  let status;
  for (const delay of [0, 2000, 5000, 10000, 15000, 15000, 15000]) {
    if (delay) await pause(delay);
    signal.throwIfAborted();
    const response = await send(origin + "/readyz", {
      redirect: "manual", signal, cache: "no-store", headers: {Accept: "application/json"},
    });
    status = response.status;
    if (response.ok && response.headers.get("content-type")?.startsWith("application/json")) {
      return (await response.json()).status === "ready" ? null : "invalid-readiness";
    }
    await response.body?.cancel();
    if (![502, 503, 504].includes(response.status)) break;
  }
  return "readiness-" + status;
}

// The browser retries a fixed, credential-free readiness GET only while this page is open.
async function landing(url, send) {
  if (url.search && !/^\?check=([1-9]|1[0-2])$/.test(url.search)) return new Response(null, {status: 404});
  const count = Number(url.searchParams.get("check"));
  try {
    const probe = await send(origin + "/readyz", {
      redirect: "manual", cache: "no-store", signal: AbortSignal.timeout(6000),
      headers: {Accept: "application/json"},
    });
    if (probe.ok && probe.headers.get("content-type")?.startsWith("application/json")
        && (await probe.json()).status === "ready") {
      return new Response(null, {status: 302, headers: {Location: origin + "/", "Cache-Control": "no-store"}});
    }
    if (!probe.bodyUsed) await probe.body?.cancel();
  } catch { /* A timeout or malformed response cannot establish readiness. */ }
  const retry = count < 12;
  const refresh = retry ? '<meta http-equiv="refresh" content="10;url=/?check=' + (count + 1) + '">' : "";
  const title = retry ? "Opening the kitchen" : "The kitchen is unavailable";
  const detail = retry ? "The server may take a moment to wake up. Checking again in 10 seconds."
    : "Automatic checks have stopped. Try again in a few minutes.";
  return new Response('<!doctype html><html lang="en"><meta charset="utf-8">' + refresh +
    '<meta name="viewport" content="width=device-width,initial-scale=1"><title>Twiggy Genie</title>' +
    '<style>body{max-width:32rem;margin:15vh auto;padding:1.5rem;background:#fff8ef;color:#29221d;font:18px/1.5 system-ui}a,b{color:#983609}h1{line-height:1.1}</style>' +
    '<main><b>Twiggy Genie</b><h1>' + title + '</h1><p>' + detail + '</p><a href="/">Check again</a></main></html>',
    {status: 503, headers: {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store",
      "Retry-After": "10", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"}});
}

export async function handle(request, send = fetch, pause = ms => new Promise(resolve => setTimeout(resolve, ms))) {
  const url = new URL(request.url);
  const token = url.pathname === "/api/eval/token" && request.method === "POST";
  const mcp = url.pathname === "/mcp" && ["GET", "POST", "DELETE"].includes(request.method);
  if (url.pathname === "/" && request.method === "GET") return landing(url, send);
  if ((!token && !mcp) || url.search) return new Response(null, {status: 404});
  const headers = new Headers();
  for (const name of ["accept", "content-type", "origin", "mcp-protocol-version",
                      "mcp-session-id", "last-event-id", "authorization"]) {
    if (request.headers.has(name) && (mcp || name !== "authorization"))
      headers.set(name, request.headers.get(name));
  }
  const signal = token ? AbortSignal.timeout(85000) : request.signal;
  try {
    const failure = token && await ready(send, signal, pause);
    if (failure) return unavailable(failure);
    const response = await send(origin + url.pathname, {
      method: request.method, headers, body: request.body, redirect: "manual", signal,
      ...(request.body ? {duplex: "half"} : {}),
    });
    if (response.status >= 300 && response.status < 400) return unavailable("redirect");
    return response;
  } catch {
    return unavailable(signal.aborted ? "timeout" : "transport");
  }
}

export default {fetch: request => handle(request)};
