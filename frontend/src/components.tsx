import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import {
  Mic,
  Plus,
  X,
  Utensils,
  Soup,
  Wheat,
  IceCreamBowl,
} from "lucide-react";
import {
  api,
  money,
  problem,
  type Profile,
  type Dish,
  type Tracking,
} from "./api";
export const chef = <img className="chef" src="/assets/genie.png" alt="" />;
export const brand = (
  <span className="brand">
    twiggy <em>genie</em>
  </span>
);
export function Modal({
  children,
  close,
  title,
}: {
  children: ReactNode;
  close: () => void;
  title: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  // Close before React detaches the dialog so Chrome can restore the opener.
  useLayoutEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  useEffect(() => {
    ref.current?.querySelector("h2")?.focus();
  }, [title]);
  return (
    <dialog
      ref={ref}
      onKeyDown={(e) => {
        if (e.key !== "Tab") return;
        const nodes = e.currentTarget.querySelectorAll<HTMLElement>(
          "button:enabled,input:enabled,select:enabled,summary",
        );
        const visible = Array.from(nodes).filter(n => n.getClientRects().length);
        const first = visible[0],
          last = visible[visible.length - 1];
        if (e.shiftKey && e.target === first) {
          e.preventDefault();
          last.focus();
        }
        if (!e.shiftKey && e.target === last) {
          e.preventDefault();
          first.focus();
        }
      }}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      aria-labelledby="title"
    >
      <div className="row">
        <h2 id="title" tabIndex={-1}>
          {title}
        </h2>
        <button className="end" aria-label="Close" onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}
export function dietLabel(diet: string) {
  if (diet === "nonveg") return "Non-vegetarian";
  if (diet === "veg") return "Vegetarian";
  return diet.charAt(0).toUpperCase() + diet.slice(1);
}

export function Fields({ profile }: { profile?: Profile }) {
  const [city, setCity] = useState(profile?.city || "Pune");
  const [custom, setCustom] = useState(false);
  return (
    <>
      <div className="row">
        <label>
          City
          <select name="city" value={city} onChange={(event) => {
            setCity(event.target.value);
            setCustom(false);
          }}>
            {[
              "Pune",
              "Bengaluru",
              "Chennai",
              "Delhi",
              "Hyderabad",
              "Mumbai",
            ].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </label>
        <label>
          Diet
          <select name="diet" defaultValue={profile?.diet || "veg"}>
            {["veg", "jain", "eggetarian", "nonveg"].map((x) => (
              <option key={x} value={x}>{dietLabel(x)}</option>
            ))}
          </select>
        </label>
      </div>
      {profile && (
        <fieldset>
          <legend>Delivery estimate</legend>
          <p>{city === profile.city ? profile.destination.label : city + " default destination"}</p>
          <label>
            <input type="checkbox" checked={custom} onChange={(event) => setCustom(event.target.checked)} />
            Edit simulated delivery point
          </label>
          {custom && (
            <>
              <p>Use a public landmark in {city} to estimate travel time. No home address needed.</p>
              <div className="row">
                <label>Latitude
                  <input name="latitude" type="number" min="-90" max="90" step="any" required
                    defaultValue={city === profile.city ? profile.destination.latitude : undefined} />
                </label>
                <label>Longitude
                  <input name="longitude" type="number" min="-180" max="180" step="any" required
                    defaultValue={city === profile.city ? profile.destination.longitude : undefined} />
                </label>
              </div>
            </>
          )}
        </fieldset>
      )}
      <label>
        Order limit in ₹ (optional)
        <input
          name="budget"
          defaultValue={profile?.budget ?? ""}
          type="number"
          min="0"
          max="999999"
          step=".01"
        />
      </label>
      <fieldset>
        <legend>Exclude listed allergens</legend>
        <div className="wrap">
          {[
            "dairy",
            "egg",
            "gluten",
            "peanut",
            "shellfish",
            "soy",
            "tree_nut",
          ].map((x) => (
            <label key={x}>
              <input
                type="checkbox"
                name="allergens"
                value={x}
                defaultChecked={profile?.allergens.includes(x)}
              />
              {x.replace("_", " ")}
            </label>
          ))}
        </div>
      </fieldset>
      <p>
        Only listed ingredients are checked. Cross-contact and unlisted
        allergens are unknown.
      </p>
    </>
  );
}
export function preferences(f: FormData) {
  return {
    city: f.get("city"),
    diet: f.get("diet"),
    allergens: f.getAll("allergens"),
    budget: f.get("budget") || null,
  };
}
export function rules(p: Profile) {
  return Object.entries(p.constraints)
    .filter(([, v]) => v != null && v !== false && String(v) !== "")
    .map(([k, v]) => {
      if (k.endsWith("_paise") && Number(v) % 100 === 99)
        return (k === "budget_paise" ? "Under " : "Each under ") + money((Number(v) + 1) / 100);
      if (k.endsWith("_paise"))
        return (
          (k === "budget_paise" ? "Order ≤ " : "Each ≤ ") +
          money(Number(v) / 100)
        );
      if (k === "unresolved") return "Unknown exclusion — please clarify";
      return (
        k.replaceAll("_", " ") +
        " · " +
        String(v).replaceAll(", ", ",").replaceAll(",", ", ")
      );
    })
    .join(" / ");
}
const photo = ["Kadai Paneer", "Chole Bhature", "Dal Makhani", "Jeera Rice"];
export function priority(d: Dish) {
  const n = photo.indexOf(d.name.split(" (")[0]);
  return n < 0 ? 4 : n;
}
export function Cards({
  dishes,
  compare = false,
  add,
  busy,
}: {
  dishes: Dish[];
  compare?: boolean;
  add: (dish: Dish) => void;
  busy: boolean;
}) {
  const cost = (d: Dish) => (d.quantity || 1) * d.price;
  const prices = dishes.map(cost);
  const times = dishes.map(d => d.eta_minutes);
  const lowest = Math.min(...prices);
  const quickest = Math.min(...times);
  const comparePrice = compare && lowest < Math.max(...prices);
  const compareTime = compare && quickest < Math.max(...times);
  return (
    <div className="grid">
      {dishes.map((d) => {
        const i = priority(d),
          qty = d.quantity || 1,
          Icon = /rice|bread|roti|naan/i.test(d.name)
            ? Wheat
            : /dal|soup|curry/i.test(d.name)
              ? Soup
              : /ice cream|halwa/i.test(d.name)
                ? IceCreamBowl
                : Utensils;
        return (
          <article key={d.dish_id}>
            <div className={"food f" + i}>
              {comparePrice && cost(d) === lowest ?
                <small className="advantage">Lowest price</small> :
                compareTime && d.eta_minutes === quickest ?
                <small className="advantage">Fastest</small> : null}
              {i === 4 && <Icon size={50} aria-hidden />}
              <button
                aria-label={"Add " + qty + " × " + d.name + " " + d.dish_id}
                aria-disabled={busy}
                onClick={() => { if (!busy) add(d); }}
              >
                <Plus />
              </button>
            </div>
            <div className="row">
              <h3>
                {qty > 1 ? qty + " × " : ""}
                {d.name}
              </h3>
              <b className="end">{money(qty * d.price)}</b>
            </div>
            <p>
              {d.restaurant_name && d.restaurant_name + " · "}
              {dietLabel(d.veg_type)} · {d.eta_minutes} min
            </p>
            <p>
              Spice {d.spice_level}/5 ·{" "}
              {d.allergens.length
                ? "Contains " + d.allergens.join(", ")
                : "No allergens listed"}
            </p>
          </article>
        );
      })}
    </div>
  );
}
type Speech = {
  start(): void;
  abort(): void;
  lang: string;
  maxAlternatives: number;
  interimResults: boolean;
  onresult: (event: { results: (ArrayLike<{ transcript: string }> & { isFinal?: boolean })[] }) => void;
  onerror: (event?: { error: string }) => void;
  onend: () => void;
};
function dictationError(code?: string) {
  switch (code) {
    case "not-allowed": return "Voice input blocked. Check site and device microphone permissions.";
    case "service-not-allowed": return "Speech service blocked. Try opening this page in Chrome or use keyboard dictation.";
    case "audio-capture": return "Can't access your microphone. Check the selected input device.";
    case "network": return "Can't reach the speech service. Try again or use keyboard dictation.";
    case "language-not-supported": return "English (India) dictation unavailable. Try keyboard dictation.";
    case "no-speech": return "No speech detected. Please try again.";
    case "aborted": return "Dictation stopped. Tap the mic to retry.";
    default: return "Voice unavailable. Please type.";
  }
}
export function Voice({ transcript, disabled, draft }: {
  transcript: (value: string) => void;
  disabled: boolean;
  draft: string;
}) {
  const active = useRef<Speech | null>(null);
  const [status, set] = useState("");
  const [choices, offer] = useState<{ original: string; draft: string; others: string[] }>();
  // Discard late results after a manual edit, mode change, submission or unmount.
  useEffect(() => {
    set("");
    offer(previous => !disabled && previous?.draft === draft ? previous : undefined);
    function abort() {
      const mic = active.current;
      active.current = null;
      mic?.abort();
      set("");
    }
    window.addEventListener("twiggy:read", abort);
    return () => {
      window.removeEventListener("twiggy:read", abort);
      abort();
    };
  }, [draft, disabled]);
  const w = window as unknown as Record<string, new () => Speech>;
  const Recognition = w.SpeechRecognition || w.webkitSpeechRecognition;
  if (!Recognition) return null;
  const listening = active.current !== null;
  function toggle() {
    if (active.current) {
      const mic = active.current;
      active.current = null;
      mic.abort();
      set("");
      return;
    }
    try {
      offer(undefined);
      window.dispatchEvent(new Event("twiggy:dictate"));
      const mic = new Recognition();
      active.current = mic;
      mic.lang = "en-IN";
      mic.maxAlternatives = 3;
      mic.interimResults = true;
      mic.onresult = (e) => {
        if (active.current !== mic) return;
        const result = e.results[0];
        const words = result?.[0]?.transcript.trim();
        if (result?.isFinal === false) {
          set(words ? "Hearing “" + words + "”…" : "Listening…");
          return;
        }
        active.current = null;
        if (!words) return set("No speech detected. Please try again.");
        set("");
        const original = draft ? draft.trimEnd() + " " : "";
        const others = Array.from(new Set(Array.from(result, item => item.transcript.trim())))
          .filter(item => item && item !== words).slice(0, 2);
        if (others.length) offer({original, draft: original + words, others});
        transcript(original + words);
      };
      mic.onerror = (event) => {
        if (active.current !== mic) return;
        active.current = null;
        set(dictationError(event?.error));
      };
      mic.onend = () => {
        if (active.current !== mic) return;
        active.current = null;
        set("No speech detected. Please try again.");
      };
      set("Listening…");
      mic.start();
    } catch {
      active.current = null;
      set("Voice unavailable. Please type.");
    }
  }
  return (
    <>
      <button
        type="button"
        disabled={disabled}
        aria-pressed={listening}
        aria-label={listening ? "Stop dictation" : "Dictate an editable message"}
        title="Browser speech recognition may process audio online. Review before sending."
        onClick={toggle}
      >
        <Mic size={20} />
      </button>
      {status && <span role="status" className="voice">{status}</span>}
      {choices && choices.draft === draft && !disabled && (
        <span role="group" aria-label="Alternative transcripts" className="voice">
          Did you mean
          {choices.others.map(words => (
            <button type="button" className="pill" key={words} onClick={() => {
              offer(undefined);
              transcript(choices.original + words);
            }}>{words}</button>
          ))}
          <button type="button" onClick={() => offer(undefined)}>Keep draft</button>
        </span>
      )}
    </>
  );
}
export function Tracker({ id, inline = false }: { id: string; inline?: boolean }) {
  const [data, update] = useState<Tracking>(),
    [err, error] = useState(""),
    [attempt, retry] = useState(0),
    [busy, wait] = useState(false);
  useEffect(() => {
    const source = new EventSource("/api/orders/" + id + "/events");
    source.addEventListener("order_status", (e) => {
      const t: Tracking = JSON.parse(e.data);
      update(t);
      error("");
      if (["CANCELLED", "DELIVERED"].includes(t.status)) source.close();
    });
    source.onopen = () => error("");
    source.onerror = () =>
      error(
        source.readyState === 2 ? "Tracking disconnected." : "Reconnecting…",
      );
    return () => source.close();
  }, [id, attempt]);
  if (inline)
    return (
      <div role="status" aria-label="Order updates">
        Order #{id.slice(0, 8)} · {err || data?.status.replaceAll("_", " ") || "Connecting…"}
        {err && <button onClick={() => retry((n) => n + 1)}>Retry tracking</button>}
      </div>
    );
  return (
    <>
      <p>Simulated delivery · #{id.slice(0, 8)}</p>
      {err && (
        <p role="alert">
          {err}{" "}
          <button onClick={() => retry((n) => n + 1)}>Retry tracking</button>
        </p>
      )}
      {data ? (
        <>
          <ol>
            {data.timeline.map((t) => (
              <li key={t.status}>
                {t.status.replaceAll("_", " ")} ·{" "}
                {new Date(t.at).toLocaleTimeString()}
              </li>
            ))}
          </ol>
          {!["CANCELLED", "DELIVERED"].includes(data.status) && (
            <p>Estimated delivery · {data.eta_minutes} min</p>
          )}
          {data.can_cancel ? (
            <button
              className="pill"
              disabled={busy}
              onClick={async () => {
                if (!window.confirm("Cancel this order? This cannot be undone.")) return;
                wait(true);
                try {
                  await api("/orders/" + id + "/cancel", {});
                  retry((n) => n + 1);
                } catch (e) {
                  error(problem(e));
                } finally {
                  wait(false);
                }
              }}
            >
              Cancel order
            </button>
          ) : (
            data.status !== "CANCELLED" && <p>Cancellation closed</p>
          )}
        </>
      ) : (
        <p>Loading timeline…</p>
      )}
    </>
  );
}

type Access = { token_id: string; expires_at: string };
const tokenPath = "/auth/mcp-tokens";

export function AssistantAccess() {
  const [tokens, setTokens] = useState<Access[]>([]);
  const [secret, setSecret] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const open = useRef(false);

  async function update(action: "list" | "issue" | "revoke", id?: string) {
    if (pending) return;
    setPending(true);
    setError("");
    setSecret("");
    try {
      if (action === "issue") {
        const {token, ...entry} = await api<Access & {token: string}>(tokenPath, {});
        if (open.current) setSecret(token);
        setTokens(items => [entry, ...items]);
      } else if (action === "revoke") {
        await api(tokenPath + "/" + encodeURIComponent(id!), undefined, "DELETE");
        setTokens(items => items.filter(item => item.token_id !== id));
      } else {
        setTokens(await api<Access[]>(tokenPath));
      }
    } catch (e) {
      setError(problem(e) + " Refresh access before retrying.");
    } finally {
      setPending(false);
    }
  }

  return (
    <details className="assistant-access" onToggle={event => {
      open.current = event.currentTarget.open;
      if (open.current) void update("list");
      else setSecret("");
    }}>
      <summary>Connect an MCP assistant</summary>
      <p>Choose Streamable HTTP and set the server URL to <code>{location.origin}/mcp</code>.</p>
      <p>Only trust a client that can manage your bag and place simulated orders. Use its private bearer token field. Never paste tokens into chat.</p>
      <button type="button" disabled={pending || !!secret || !!error}
        onClick={() => update("issue")}>Create personal token</button>
      {secret && <>
        <p>Copy now. This token disappears when you close this section.</p>
        <input aria-label="New personal token" type="password" readOnly autoComplete="off"
          value={secret} onFocus={e => e.currentTarget.select()} />
        <button type="button" onClick={async () => {
          try {
            await navigator.clipboard.writeText(secret);
            setSecret("");
            setError("");
          } catch {
            setError("Clipboard unavailable. Revoke this token and try a secure browser.");
          }
        }}>Copy token and hide</button>
      </>}
      {pending && <p role="status">Updating access…</p>}
      {error && <p role="alert">{error}</p>}
      <button type="button" disabled={pending} onClick={() => update("list")}>Refresh access</button>
      {!pending && !error && !tokens.length && <p>No active personal tokens.</p>}
      {tokens.map(t => <p key={t.token_id}>
        {t.token_id.slice(0,8)} · Expires {new Date(t.expires_at).toLocaleString("en-IN")}
        <button type="button" disabled={pending} onClick={() => {
          if (confirm("Revoke this assistant’s access immediately?")) void update("revoke", t.token_id);
        }}>Revoke access</button>
      </p>)}
    </details>
  );
}
