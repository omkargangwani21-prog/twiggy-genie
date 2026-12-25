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

export async function handle(request, send = fetch, pause = ms => new Promise(resolve => setTimeout(resolve, ms))) {
  const url = new URL(request.url);
  const token = url.pathname === "/api/eval/token" && request.method === "POST";
  const mcp = url.pathname === "/mcp" && ["GET", "POST", "DELETE"].includes(request.method);
  if (url.pathname === "/" && request.method === "GET") return Response.redirect(origin, 302);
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
