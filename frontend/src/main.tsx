import { useEffect, useRef, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowUp,
  Sun,
  Moon,
  ShoppingBag,
  History,
  SlidersHorizontal,
  Minus,
  Plus,
  Trash2,
  Search,
} from "lucide-react";
import {
  api,
  ApiError,
  csrf,
  money,
  problem,
  streamTurn,
  type Dish,
  type Restaurant,
  type Profile,
  type Order,
  type Bag,
  type Line,
  type Quote,
  type Item,
} from "./api";
import {
  brand,
  chef,
  dietLabel,
  Modal,
  Fields,
  AssistantAccess,
  preferences,
  rules,
  priority,
  Cards,
  Voice,
  Tracker,
} from "./components";
import "./style.css";
import { GroupOrder, ReadReply } from "./extras";

function App() {
  const [dark, theme] = useState(() =>
    localStorage.theme
      ? localStorage.theme === "dark"
      : matchMedia("(prefers-color-scheme:dark)").matches,
  );
  const [profile, set] = useState<Profile | null>(),
    [inference, mode] = useState("off"),
    [signup, toggle] = useState(false),
    [error, report] = useState(""),
    [busy, wait] = useState(false);
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
  }, [dark]);
  async function load() {
    report("");
    try {
      mode(
        (await api<{ inference: string }>("/capabilities")).inference,
      );
      set(await api<Profile>("/me"));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) set(null);
      else report(problem(e));
    }
  }
  useEffect(() => {
    void load();
  }, []);
  const [visible, reveal] = useState(false);
  const [draft, check] = useState("");
  const [repeat, confirm] = useState("");
  const issue = draft.trim() !== draft ? "Remove spaces at the start or end." :
    draft.length < 8 ? "Use at least 8 characters." :
    draft !== repeat ? "Passwords must match." : "";
  async function auth(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (signup && issue) return report(issue);
    const f = new FormData(e.currentTarget);
    wait(true);
    report("");
    try {
      await api("/auth/" + (signup ? "signup" : "login"), {
        email: f.get("email"),
        password: f.get("password"),
        profile: signup ? preferences(f) : undefined,
      });
      check(""); confirm(""); reveal(false);
      await load();
      if (!csrf()) report("Secure cookies required. Open the HTTPS address.");
    } catch (e) {
      report(problem(e));
    } finally {
      wait(false);
    }
  }
  const appearance = (
    <button
      aria-label={dark ? "Light theme" : "Dark theme"}
      onClick={() => {
        localStorage.theme = dark ? "light" : "dark";
        theme(!dark);
      }}
    >
      {dark ? <Sun /> : <Moon />}
    </button>
  );
  if (profile)
    return (
      <Kitchen
        initial={profile}
        inference={inference}
        appearance={appearance}
        exit={() => {
          set(null);
          toggle(false);
        }}
      />
    );
  return (
    <>
      <header>
        {brand}
        <div className="end">{appearance}</div>
      </header>
      <main className="auth">
        <div>
          {chef}
          <h1>
            Hungry, <em>friend?</em>
          </h1>
          <p>Tell Genie your cravings and budget. Review your bag before approving a simulated order.</p>
          <small>Using an AI assistant? Sign in, then open Preferences → Connect an MCP assistant.</small>
        </div>
        <section>
          {profile === null ? (
            <form onSubmit={auth}>
              <small>Genie’s kitchen · Simulated orders</small>
              <h2>{signup ? "Create an account" : "Welcome back"}</h2>
              <label>
                Email
                <input
                  required
                  name="email"
                  type="email"
                  autoComplete="email"
                />
              </label>
              <label>
                Password
                <input
                  required
                  name="password"
                  type={visible ? "text" : "password"}
                  value={draft}
                  onChange={e => check(e.target.value)}
                  minLength={signup ? 8 : 1}
                  maxLength={128}
                  autoComplete={signup ? "new-password" : "current-password"}
                />
              </label>
              <button className="pill" type="button" aria-pressed={visible} onClick={() => reveal(!visible)}>
                {visible ? "Hide password" : "Show password"}
              </button>
              {signup && <>
                <small>8–128 characters. Mix uppercase and lowercase letters, numbers and symbols.</small>
                <label>Confirm password
                  <input required type={visible ? "text" : "password"} autoComplete="new-password"
                    maxLength={128} value={repeat} onChange={e => confirm(e.target.value)} />
                </label>
                <small aria-live="polite">{draft && (issue || "Passwords match")}</small>
                <Fields />
              </>}
              <button className="primary" disabled={busy}>
                {busy ? "Please wait…" : signup ? "Create account" : "Sign in"}
              </button>
              <button
                type="button"
                onClick={() => {
                  check(""); confirm(""); reveal(false);
                  toggle(!signup);
                  report("");
                }}
              >
                {signup ? "Already registered? Sign in" : "Create an account"}
              </button>
            </form>
          ) : error ? (
            <button onClick={load}>Retry connection</button>
          ) : (
            <p role="status">Opening the kitchen…</p>
          )}
          {error && <p role="alert">{error}</p>}
        </section>
      </main>
    </>
  );
}
type Panel =
  | "Preferences"
  | "Group order"
  | "Your bag"
  | "Review order"
  | "Second approval"
  | "Orders"
  | "Track order"
  | "";
function stage(event?: string) {
  if (!event?.endsWith(" · running")) return "Working on your request…";
  const actions: Record<string, string> = {
    find_dishes: "Finding matching dishes…", search_restaurants: "Searching restaurants…",
    get_menu: "Checking the menu…", view_cart: "Checking your bag…",
    preview_order: "Preparing your order preview…", place_order: "Placing your approved order…",
    track_order: "Checking delivery…", cancel_order: "Cancelling your order…",
  };
  return actions[event.split(" ")[0]] || "Updating your bag…";
}

function Kitchen({
  initial,
  inference,
  appearance,
  exit,
}: {
  initial: Profile;
  inference: string;
  appearance: React.ReactNode;
  exit: () => void;
}) {
  const [quickCommands, setQuickCommands] = useState(false);
  const chatEnabled = quickCommands || ["test", "live", "groq-free"].includes(inference);
  const [me, profile] = useState(initial),
    [cart, bag] = useState<Bag>(),
    [places, restaurants] = useState<Restaurant[]>([]),
    [venue, choose] = useState(""),
    [menu, fill] = useState<Dish[]>([]),
    [filter, search] = useState("");
  const [invite, setInvite] = useState(() => location.hash.match(/^#join=([A-Za-z0-9_-]{43})$/)?.[1]);
  const [panel, open] = useState<Panel>(invite ? "Group order" : ""),
    [quote, review] = useState<Quote>(),
    [history, orders] = useState<Order[]>([]),
    [order, track] = useState("");
  const [input, type] = useState(""),
    [log, append] = useState<string[]>([]),
    [trace, activity] = useState<string[]>([]),
    [matches, results] = useState<Dish[]>(),
    [chat, room] = useState(false);
  const [busy, wait] = useState(false),
    [err, error] = useState(""),
    [announcement, speak] = useState("");
  const composer = useRef<HTMLInputElement>(null),
    conversation = useRef<string | undefined>(undefined),
    session = useRef(csrf()),
    lock = useRef(false);
  const focus = () =>
    requestAnimationFrame(() =>
      composer.current?.focus({ preventScroll: true }),
    );
  const count = cart?.items.reduce((n, i) => n + i.quantity, 0) || 0;
  const rulesText = rules(me);
  const [fastest, sortByTime] = useState(false);
  const bagRestaurant = places.find(v => v.restaurant_id === cart?.restaurant_id)?.name;
  const currentPlace = places.find(v => v.restaurant_id === venue);
  const [expanded, expand] = useState(true);
  const visibleMenu = menu.filter(d => d.name.toLowerCase().includes(filter.trim().toLowerCase()));
  async function readMenu(id: string) {
    const rows = id
      ? (await api<{ dishes: Dish[] }>("/restaurants/" + id + "/menu")).dishes
      : [];
    const ranked = rows
      .filter((d) => d.eligible)
      .sort((a, b) => priority(a) - priority(b) || a.price - b.price);
    const featured = ranked.filter(
      (d, i) => ranked.findIndex((x) => x.name.split(" (")[0] === d.name.split(" (")[0]) === i,
    );
    fill([...featured, ...ranked.filter((d) => !featured.includes(d))]);
    choose(id);
    search("");
  }
  async function refresh() {
    const [p, c, r] = await Promise.all([
      api<Profile>("/me"),
      api<Bag>("/cart"),
      api<{ restaurants: Restaurant[] }>("/restaurants?limit=50"),
    ]);
    profile(p);
    bag(c);
    restaurants(r.restaurants);
    const ids = r.restaurants.map((v) => v.restaurant_id);
    await readMenu(
      [c.restaurant_id, venue, "R041"].find(
        (x): x is string => !!x && ids.includes(x),
      ) ||
        ids[0] ||
        "",
    );
  }
  async function run(fn: () => Promise<void>) {
    if (lock.current) return;
    if (csrf() !== session.current) {
      exit();
      return;
    }
    lock.current = true;
    wait(true);
    error("");
    try {
      await fn();
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        exit();
        return;
      }
      error(problem(e));
      review(undefined);
      results(undefined);
      if (panel === "Review order" || panel === "Second approval") {
        open((current) =>
          current === "Review order" || current === "Second approval"
            ? "Your bag"
            : current,
        );
      }
      try {
        await refresh();
      } catch {
        /* retain last snapshot while offline */
      }
    } finally {
      wait(false);
      lock.current = false;
    }
  }
  useEffect(() => {
    function join() {
      const token = location.hash.match(/^#join=([A-Za-z0-9_-]{43})$/)?.[1];
      if (token) {
        window.history.replaceState(null, "", location.pathname + location.search);
        setInvite(token);
        open("Group order");
      }
    }
    join();
    window.addEventListener("hashchange", join);
    return () => window.removeEventListener("hashchange", join);
  }, []);
  useEffect(() => {
    void run(refresh);
    function check() {
      if (csrf() !== session.current) exit();
    }
    window.addEventListener("focus", check);
    return () => window.removeEventListener("focus", check);
  }, []);
  function close() {
    setInvite(undefined);
    open("");
    error("");
    review(undefined);
    requestAnimationFrame(() => {
      if (!document.activeElement || document.activeElement === document.body)
        focus();
    });
  }
  function navigate(to: Panel) {
    if (!lock.current) {
      error("");
      open(to);
    }
  }
  function switchRoom(on: boolean) {
    room(on);
    focus();
    window.scrollTo(0, 0);
  }
  function switchOrderingMode() {
    setQuickCommands((enabled) => !enabled);
    type("");
    append([]);
    activity([]);
    results(undefined);
    error("");
    switchRoom(false);
  }
  function changed(c: Bag) {
    bag(c);
    review(undefined);
    results(undefined);
    speak(
      "Bag updated · " +
        c.items.reduce((n, i) => n + i.quantity, 0) +
        " items · " +
        money(c.total),
    );
  }
  function add(d: Dish | Item) {
    void run(async () => {
      const c = await api<Bag>("/cart/items", {
        dish_id: d.dish_id,
        quantity: d.quantity || 1,
        request_id: crypto.randomUUID(),
        expected_version: cart?.version,
      });
      changed(c);
      if (panel === "Orders") open("Your bag");
      else focus();
    });
  }
  function edit(line: Line, q: number) {
    void run(async () => {
      const url = "/cart/items/" + line.line_id;
      changed(
        q
          ? await api<Bag>(
              url,
              { quantity: q, expected_version: cart!.version },
              "PATCH",
            )
          : await api<Bag>(
              url + "?expected_version=" + cart!.version,
              undefined,
              "DELETE",
            ),
      );
      if (!q)
        requestAnimationFrame(() =>
          (
            document.querySelector<HTMLButtonElement>(
              'dialog button[aria-label="Close"]',
            ) ||
            document.querySelector<HTMLButtonElement>("aside button:enabled") ||
            composer.current
          )?.focus(),
        );
    });
  }
  async function preview() {
    const q = await api<Quote>("/orders/preview", {
      expected_version: cart!.version,
    });
    review(q);
    open("Review order");
  }
  function placed(id: string) {
    track(id);
    open("Track order");
    review(undefined);
    results(undefined);
  }
  async function approve() {
    const q = quote!;
    if (q.approval_id) {
      await send("", { type: "approve", approval_id: q.approval_id });
      return;
    }
    const response = await api<Quote & { order_id?: string }>("/orders", {
      confirmation_id: q.confirmation_id,
      high_value_confirmation_id: q.high_value_confirmation_id,
    });
    if (response.stage === 2) {
      review({ ...q, ...response });
      open("Second approval");
    } else if (response.order_id) {
      placed(response.order_id);
      await refresh();
    }
  }
  async function send(
    text: string,
    action?: { type: string; approval_id?: string },
  ) {
    const turn = await api<{ turn_id: string; conversation_id: string }>(
      "/chat/turns",
      {
        client_turn_id: crypto.randomUUID(),
        conversation_id: conversation.current,
        text: text || undefined,
        action,
        quick_command: text && quickCommands ? true : undefined,
      },
    );
    conversation.current = turn.conversation_id;
    type("");
    review(undefined);
    results(undefined);
    open("");
    room(true);
    focus();
    append((a) => [
      ...a,
      "You · " +
        (text ||
          (action?.type === "approve"
            ? "Approve " + money(quote!.total)
            : "Stop checkout")),
    ]);
    let pending: Quote | undefined,
      receipt = "";
    await streamTurn(turn.turn_id, {
      tool_started: (e) => activity((a) => [...a, e.tool + " · running"]),
      tool_completed: (e) =>
        activity((a) => [
          ...a.slice(0, -1),
          e.tool + (e.ok ? " · complete" : " · failed"),
        ]),
      text_delta: (e) => append((a) => [...a, e.text]),
      recommendations: (e) => results(e.dishes),
      cart_updated: changed,
      preview_ready: (e) => {
        pending = e.stage === 2 ? { ...quote!, ...e } : e;
      },
      order_status: (e) => {
        receipt = e.order_id;
      },
      error: (e) => {
        error(e.message);
        if (action?.type === "approve" && !receipt) open("Your bag");
      },
      done: () => {},
    });
    if (receipt) placed(receipt);
    await refresh();
    if (pending) {
      review(pending);
      open(pending.stage === 2 ? "Second approval" : "Review order");
    } else if (!receipt) focus();
  }
  function ask(text: string) {
    if (!text.trim()) return;
    if (chatEnabled) void run(() => send(text.trim()));
    else
      void run(async () => {
        const r = await api<{ restaurants: Restaurant[] }>(
          "/restaurants?limit=50&query=" + encodeURIComponent(text.trim()),
        );
        const menus = await Promise.all(
          r.restaurants.map(async (v) => {
            const m = await api<{ dishes: Dish[] }>(
              "/restaurants/" +
                v.restaurant_id +
                "/menu?query=" +
                encodeURIComponent(text.trim()),
            );
            return m.dishes
              .filter((d) => d.eligible)
              .map((d) => ({
                ...d,
                restaurant_id: v.restaurant_id,
                restaurant_name: v.name,
              }));
          }),
        );
        results(menus.flat());
        append(["Search · " + text]);
        type("");
        switchRoom(true);
      });
  }
  async function list() {
    orders(await api<Order[]>("/orders"));
    open("Orders");
  }
  const alert = err && (
    <div role="alert">
      {err}{" "}
      <button disabled={busy} onClick={() => run(refresh)}>
        Refresh bag & menu
      </button>
    </div>
  );
  const receipt = (
    <>
      <small>Live bag · {bagRestaurant || me.city}</small>
      {!count && <p>Your bag is empty.</p>}
      {cart?.items.map((l) => (
        <div className="line" key={l.line_id}>
          <div className="row">
            <strong>{l.name}</strong>
            <b className="end">{money(l.line_total)}</b>
          </div>
          <div className="row">
            <button
              aria-label={"Decrease " + l.name}
              disabled={l.quantity === 1}
              onClick={() => edit(l, l.quantity - 1)}
            >
              <Minus />
            </button>
            {l.quantity}
            <button
              aria-label={"Increase " + l.name}
              disabled={l.quantity === 99}
              onClick={() => edit(l, l.quantity + 1)}
            >
              <Plus />
            </button>
            <button
              className="end"
              aria-label={"Remove " + l.name}
              onClick={() => edit(l, 0)}
            >
              <Trash2 />
            </button>
          </div>
        </div>
      ))}
      {cart?.warnings.map((w) => (
        <p className="warn" key={w}>
          {w}
        </p>
      ))}
      <div className="row">
        <h3>Total</h3>
        <b className="end">{money(cart?.total || 0)}</b>
      </div>
      {!!count && <button className="pill" disabled={busy} onClick={() => navigate("Group order")}>Group order</button>}
      {cart?.budget != null && <p>Order limit · {money(cart.budget)}</p>}
      <button
        className="primary"
        disabled={!count || !!cart?.warnings.length || busy}
        onClick={() => run(preview)}
      >
        Review order
      </button>
    </>
  );
  const bar = (
    <form
      className="bar"
      onSubmit={(e) => {
        e.preventDefault();
        ask(input);
      }}
    >
      <input
        ref={composer}
        required
        autoComplete="off"
        aria-label={quickCommands ? "Enter a quick command" : chatEnabled ? "Ask Genie" : "Search dishes"}
        maxLength={chatEnabled ? 1000 : 100}
        value={input}
        onChange={(e) => type(e.target.value)}
        placeholder={quickCommands
          ? menu[0] ? `Look up ${menu[0].dish_id}…` : "Show my cart…"
          : chatEnabled ? "Ask for paneer under ₹250…" : "Search dishes by name…"}
      />
      <Voice
        key={quickCommands ? "commands" : "default"}
        disabled={busy}
        draft={input}
        transcript={(s) => {
          type(s.slice(0, chatEnabled ? 1000 : 100));
          focus();
        }}
      />
      <button aria-label="Send" className="ask" disabled={busy}>
        {chatEnabled ? <ArrowUp /> : <Search />}
      </button>
    </form>
  );
  const options = quickCommands
    ? [
        ...(!chat && menu[0] ? [`Look up ${menu[0].dish_id}`] : []),
        ...(matches?.length === 1 ? ["Add the dish you recommended"] : []),
        "Show my cart",
        "Review",
        ...(chat ? ["Stop checkout"] : []),
      ]
    : chatEnabled
    ? chat
      ? ["Mild only", "Review", "Stop checkout"]
      : ["Paneer under ₹250", "Mild only", "Kuch teekha"]
    : ["Paneer", "Chole", "Jeera Rice"];
  const shortcuts = (
    <div className="wrap">
      {(chatEnabled ? [...options, "Suggest for now", "My usual", ...(order ? ["Show my last order", "Cheaper than my usual", "Try something different"] : [])] : options).filter(t => !chat || expanded || ["Review", "Stop checkout"].includes(t)).map((t) => (
        <button
          className="pill"
          key={t}
          disabled={busy}
          onClick={() =>
            t === "Stop checkout"
              ? run(() => send("", { type: "stop" }))
              : ask(t)
          }
        >
          {t}
        </button>
      ))}
    </div>
  );
  const cardList = (items: Dish[], compare = false) => (
    <Cards compare={compare} dishes={items} busy={busy} add={add} />
  );
  return (
    <>
      <header>
        <button onClick={() => switchRoom(false)}>{brand}</button>
        <button
          className="end"
          disabled={busy}
          aria-label="Preferences"
          onClick={() => navigate("Preferences")}
        >
          <SlidersHorizontal />
          <span>
            {me.city} · {dietLabel(me.diet)}
          </span>
        </button>
        <button disabled={busy} aria-label="Orders" onClick={() => run(list)}>
          <History />
          <span>Orders</span>
        </button>
        {appearance}
        <button
          className="primary"
          disabled={busy}
          aria-label={"Bag · " + count}
          onClick={() => navigate("Your bag")}
        >
          <ShoppingBag />
          {count}
        </button>
      </header>
      <main>
        <div className="notice">
          {inference === "test" ? "Test adapter · No live AI" : inference === "groq-free" ? "Groq Free · Live chat" : inference === "live" ? "Nebius · Metered chat" : quickCommands ? "Quick commands · No live AI" : "Manual search · AI offline"} ·
          Simulated orders
          {inference === "off" && (
            <button className="switch-ordering" disabled={busy} onClick={switchOrderingMode}>
              {quickCommands ? "Use menu search" : "Use quick commands"}
            </button>
          )}
        </div>
        {rulesText && <div className="rules">Chat filters · {rulesText}
          <button className="pill" disabled={busy} onClick={() => navigate("Preferences")}>Edit filters</button>
        </div>}
        {!panel && alert}
        {!chat && log.length > 0 && (
          <button onClick={() => switchRoom(true)}>
            ← Back to {chatEnabled ? "conversation" : "search"}
          </button>
        )}
        {!panel &&
          cart?.warnings.length !== 0 &&
          cart?.warnings.map((w) => (
            <p className="warn" key={w}>
              {w} <button disabled={busy} onClick={() => navigate("Your bag")}>Edit bag</button>
            </p>
          ))}
        {busy && (
          <div className="progress" role="status">
            {stage(trace.at(-1))}
          </div>
        )}
        <div role="status" className="sr">
          {announcement}
        </div>
        {!chat ? (
          <>
            <section className="hero">
              <div>
                <small>Genie’s kitchen &nbsp; / &nbsp; {me.city}</small>
                <h1>
                  Hungry, <em>friend?</em>
                </h1>
                <p className="guide">Tell me a dish and budget. I’ll filter by your preferences and ask before ordering.</p>
                {bar}
                {shortcuts}
              </div>
              {chef}
            </section>
            <div className="menuhead">
              <div><h2>On the menu</h2><small>Illustrative images</small></div>
              {menu.length > 4 && (
                <input
                  className="filter"
                  placeholder="Filter this menu"
                  aria-label="Filter this menu"
                  value={filter}
                  onChange={(e) => search(e.target.value)}
                />
              )}
              {!!places.length && (
                <select
                  aria-label="Restaurant"
                  value={venue}
                  onChange={(e) => run(() => readMenu(e.target.value))}
                >
                  {(fastest ? [...places].sort((a,b) => a.eta_minutes - b.eta_minutes) : places).map((v) => (
                    <option key={v.restaurant_id} value={v.restaurant_id}>
                      {v.name} · {v.cuisine}
                    </option>
                  ))}
                </select>
              )}
            </div>
            <div className="place-info">
              {currentPlace && <span>{currentPlace.is_open ? "Open" : "Closed"} · ★ {currentPlace.rating} · {currentPlace.eta_minutes} min · {visibleMenu.length} dishes</span>}
              {places.length > 1 && <button aria-pressed={fastest} onClick={() => sortByTime(!fastest)}>{fastest ? "Reset sort" : "Fastest first"}</button>}
              {filter && <button onClick={() => search("")}>Clear filter</button>}
            </div>
            {cardList(visibleMenu)}
            {!busy && !visibleMenu.length && <p>No dishes match. Try another name or check preferences.</p>}
          </>
        ) : (
          <div className="room">
            <section>
              <button aria-label="Full menu" onClick={() => switchRoom(false)}>
                ← Full menu
              </button>
              <div
                className="messages"
                tabIndex={0}
                aria-label="Conversation"
                ref={(el) => {
                  if (el) el.scrollTop = el.scrollHeight;
                }}
              >
                {log.map((s, i) => (
                  <div className={s.startsWith("You ·") ? "mine" : ""} key={i}>
                    {s}
                  </div>
                ))}
                {order && !panel && <Tracker key={order} id={order} inline />}
              </div>
              {!busy && !panel && <ReadReply messages={log} />}
              {trace.length > 0 && (
                <details>
                  <summary>Activity · {trace.length} · {trace.at(-1)?.endsWith("failed") ? "Needs attention" : busy ? "In progress" : "Finished"}</summary>
                  {trace.map((s, i) => (
                    <p key={i}><b>{stage(s.split(" ")[0] + " · running").replace("…", "")}</b>
                      {s.endsWith("complete") ? " ✓" : s.endsWith("failed") ? " · Failed" : "…"}
                      <small className="technical">{s}</small></p>
                  ))}
                </details>
              )}
              {matches?.length === 0 && (
                <p>
                  No matches. Try a different dish or check your preferences.
                </p>
              )}
              {matches && cardList(matches, true)}
              <div className="follow">
                <div className="chat-tools">
                  <button aria-expanded={expanded} onClick={() => expand(!expanded)}>{expanded ? "Hide" : "Show"} suggestions</button>
                  {!!count && <button disabled={busy} onClick={() => navigate("Your bag")}>Bag · {money(cart!.total)}</button>}
                </div>
                {shortcuts}
                {bar}
              </div>
            </section>
            <aside>{receipt}</aside>
          </div>
        )}
        <footer>
          Illustrative food images · Listed allergens only. Cross-contact is
          unknown.
        </footer>
      </main>
      {panel && (
        <Modal title={panel} close={close}>
          {alert}
          {panel === "Preferences" && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                void run(async () => {
                  await api(
                    "/me",
                    {
                      ...preferences(f),
                      ...(f.has("latitude") ? {
                        latitude: Number(f.get("latitude")),
                        longitude: Number(f.get("longitude")),
                      } : {}),
                      expected_version: me.version,
                      reset_chat_constraints: f.has("reset"),
                    },
                    "PATCH",
                  );
                  review(undefined);
                  results(undefined);
                  await refresh();
                  open("");
                  switchRoom(false);
                });
              }}
            >
              <Fields profile={me} />
              {rulesText && (
                <>
                  <p>{rulesText}</p>
                  <label>
                    <input name="reset" type="checkbox" />
                    Clear all chat filters on save
                  </label>
                </>
              )}
              <button className="primary" disabled={busy}>
                Save preferences
              </button>
              <button
                type="button"
                onClick={() =>
                  run(async () => {
                    await api("/auth/logout", {});
                    exit();
                  })
                }
              >
                Sign out
              </button>
            </form>
          )}
          {panel === "Preferences" && <AssistantAccess />}
          {busy && <p role="status">{quote ? "Checking approval…" : stage(trace.at(-1))}</p>}
          {panel === "Group order" && <GroupOrder key={invite || "host"} invite={invite} busy={busy} run={run}
            accept={async (choice) => {
              await api("/cart/items", { ...choice, quantity: 1, expected_version: cart?.version });
              changed(await api<Bag>("/cart"));
            }} />}
          {panel === "Your bag" && receipt}
          {panel === "Orders" && (
            <>
              {!history.length && <p>No orders yet.</p>}
              {history.map((o) => (
                <section className="line" key={o.order_id}>
                  <h3>{o.restaurant_name || "Simulated order"}</h3>
                  <p>{o.status.replaceAll("_", " ")}</p>
                  <b>
                    {money(o.total)} · {new Date(o.placed_at).toLocaleString("en-GB", {dateStyle:"medium", timeStyle:"short"})}
                  </b>
                  <button onClick={() => placed(o.order_id)}>
                    Track order
                  </button>
                  {o.items.map((i) => (
                    <button key={i.dish_id} onClick={() => add(i)}>
                      Add again · {i.quantity} × {i.name}
                    </button>
                  ))}
                </section>
              ))}
              <p>
                Repeat items use current prices and restrictions. Review before
                placing.
              </p>
            </>
          )}
          {panel === "Track order" && (
            <>
              <Tracker id={order} />
              <button disabled={busy} onClick={() => run(list)}>All orders</button>
            </>
          )}
          {quote && (
            <>
              {quote.stage === 2 && (
                <p className="warn">
                  Above ₹2,000. Confirm this exact amount a second time to place
                  your order.
                </p>
              )}
              {bagRestaurant && cart?.version === quote.cart_version &&
                quote.items.every(item => cart.items.some(line => line.line_id === item.line_id)) &&
                <h3>{bagRestaurant}</h3>}
              {quote.items.map((i) => (
                <div key={i.line_id} className="row line">
                  {i.quantity} × {i.name}
                  <b className="end">{money(i.line_total)}</b>
                </div>
              ))}
              <p>
                {quote.destination} · {quote.eta_minutes} min
              </p>
              <details><summary>Order details</summary>Bag v{quote.cart_version}</details>
              <p>
                Expires {new Date(quote.expires_at).toLocaleTimeString()} ·
                Simulated order
              </p>
              <button
                className="primary"
                disabled={busy}
                onClick={() => run(approve)}
              >
                {quote.stage === 2
                  ? "Confirm again"
                  : quote.requires_extra_confirmation
                    ? "Approve total"
                    : "Place order"}{" "}
                · {money(quote.total)}
              </button>
              <button
                onClick={() =>
                  quote.stage === 2
                    ? run(preview)
                    : (review(undefined), open("Your bag"))
                }
              >
                {quote.stage === 2 ? "Back to review" : "Back to bag"}
              </button>
              {quote.approval_id && (
                <button onClick={() => run(() => send("", { type: "stop" }))}>
                  Stop checkout
                </button>
              )}
            </>
          )}
        </Modal>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
