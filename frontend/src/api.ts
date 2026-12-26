export type Profile = {
  version: number;
  city: string;
  destination: { label: string; latitude: number; longitude: number };
  diet: string;
  allergens: string[];
  budget: number | null;
  constraints: Record<string, string[] | boolean | string | number | null>;
};
export type Dish = {
  dish_id: string;
  name: string;
  price: number;
  veg_type: string;
  allergens: string[];
  spice_level: number;
  eta_minutes: number;
  eligible: boolean;
  restaurant_name?: string;
  restaurant_id?: string;
  quantity?: number;
};
export type Restaurant = {
  rating: number;
  eta_minutes: number;
  is_open: boolean;
  restaurant_id: string;
  name: string;
  cuisine: string;
};
export type Item = { dish_id: string; name: string; quantity: number };
export type Line = Item & {
  line_id: string;
  line_total: number;
  unit_price: number;
};
export type Bag = {
  cart_id: string;
  version: number;
  restaurant_id: string | null;
  total: number;
  items: Line[];
  warnings: string[];
  budget: number | null;
};
export type Quote = {
  stage?: number;
  cart_version: number;
  items: Line[];
  total: number;
  destination: string;
  eta_minutes: number;
  expires_at: string;
  requires_extra_confirmation: boolean;
  confirmation_id?: string;
  approval_id?: string;
  high_value_confirmation_id?: string;
};
export type Order = {
  restaurant_name: string | null;
  status: string;
  order_id: string;
  total: number;
  placed_at: string;
  items: Item[];
};
export type Tracking = {
  status: string;
  eta_minutes: number;
  can_cancel: boolean;
  timeline: { status: string; at: string }[];
};
export const money = (value: number) =>
  "₹" + value.toLocaleString("en-IN", { maximumFractionDigits: 2 });
export const csrf = () =>
  document.cookie
    .split("; ")
    .find((c) => c.startsWith("__Host-twiggy_csrf="))
    ?.split("=")[1] || "";
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  body?: unknown,
  method = body === undefined ? "GET" : "POST",
): Promise<T> {
  const r = await fetch("/api" + path, {
    method,
    headers:
      method === "GET"
        ? {}
        : { "Content-Type": "application/json", "X-CSRF-Token": csrf() },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(15000),
  });
  if (r.status === 204) return undefined as T;
  const json = await r.json().catch(() => null);
  if (r.ok && json?.error?.code === "EXTRA_CONFIRMATION_REQUIRED")
    return { ...json.data, stage: 2 };
  if (!r.ok || !json || json.ok === false) {
    const message = json?.error?.message || json?.detail;
    throw new ApiError(
      typeof message === "string"
        ? message
        : "Couldn’t reach the kitchen. Check your connection.",
      r.status,
    );
  }
  return json;
}
export function problem(e: unknown) {
  return e instanceof ApiError
    ? e.message
    : "Connection interrupted. Check your bag and orders before trying again.";
}
type Events = {
  tool_started: { tool: string };
  tool_completed: { tool: string; ok: boolean };
  recommendations: { dishes: Dish[] };
  cart_updated: Bag;
  preview_ready: Quote;
  text_delta: { text: string };
  order_status: { order_id: string };
  error: { message: string };
  done: { ok: boolean };
};
export function streamTurn(
  id: string,
  handlers: { [K in keyof Events]: (data: Events[K]) => void },
) {
  return new Promise<void>((resolve, reject) => {
    const source = new EventSource("/api/chat/turns/" + id + "/events");
    function close() {
      clearTimeout(timer);
      source.close();
    }
    function fail() {
      close();
      reject(new Error("Disconnected"));
    }
    const timer = setTimeout(fail, 95000);
    source.onerror = () => {
      if (source.readyState === EventSource.CLOSED) fail();
    };
    for (const key of Object.keys(handlers) as (keyof Events)[]) {
      source.addEventListener(key, (event) => {
        if (!(event instanceof MessageEvent)) return;
        try {
          handlers[key](JSON.parse(event.data));
          if (key === "done") {
            close();
            resolve();
          }
        } catch {
          fail();
        }
      });
    }
  });
}
