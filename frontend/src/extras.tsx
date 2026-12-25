import { useEffect, useRef, useState } from "react";
import { api, money, problem, type Dish } from "./api";

export function ReadReply({ messages }: { messages: string[] }) {
  const active = useRef<SpeechSynthesisUtterance | null>(null);
  const [reading, setReading] = useState(false);
  const [error, setError] = useState(false);
  let start = messages.length;
  while (start > 0 && !messages[start - 1].startsWith("You ·")) start--;
  const reply = messages.slice(start).join(" ");
  useEffect(() => {
    function stop() {
      if (!active.current) return;
      active.current = null;
      window.speechSynthesis.cancel();
      setReading(false);
    }
    window.addEventListener("twiggy:dictate", stop);
    return () => {
      window.removeEventListener("twiggy:dictate", stop);
      stop();
    };
  }, [reply]);
  if (!reply || !window.speechSynthesis || !window.SpeechSynthesisUtterance) return null;

  function toggle() {
    if (reading) {
      active.current = null;
      window.speechSynthesis.cancel();
      setReading(false);
      return;
    }
    window.dispatchEvent(new Event("twiggy:read"));
    const speech = new SpeechSynthesisUtterance(reply.replace(/₹/g, "rupees "));
    speech.lang = "en-IN";
    active.current = speech;
    speech.onend = () => {
      if (active.current !== speech) return;
      active.current = null;
      setReading(false);
    };
    speech.onerror = e => {
      if (active.current !== speech) return;
      active.current = null;
      setReading(false);
      if (!["canceled", "interrupted"].includes(e.error)) setError(true);
    };
    setError(false);
    setReading(true);
    try {
      window.speechSynthesis.speak(speech);
    } catch {
      active.current = null;
      setReading(false);
      setError(true);
    }
  }
  return <>
    <button className="pill" onClick={toggle}>{reading ? "Stop reading" : "Read reply aloud"}</button>
    {error && <small role="status">Audio unavailable. Read the reply above.</small>}
  </>;
}

type Choice = { request_id: string; dish_id: string; name: string; price: number };
type Host = { active: boolean; choices: Choice[] };
type Guest = { restaurant: string; dishes: Dish[]; selected: string | null };

export function GroupOrder({ invite, busy, run, accept }: {
  invite?: string;
  busy: boolean;
  run: (fn: () => Promise<void>) => Promise<void>;
  accept: (choice: Pick<Choice, "request_id" | "dish_id">) => Promise<void>;
}) {
  const [host, setHost] = useState<Host>();
  const [guest, setGuest] = useState<Guest>();
  const [link, setLink] = useState("");
  const [error, setError] = useState("");
  const refresh = async () => setHost(await api<Host>("/group"));
  useEffect(() => {
    let active = true;
    const load = invite
      ? api<Guest>("/group/visit", {invite}).then(data => active && setGuest(data))
      : api<Host>("/group").then(data => active && setHost(data));
    load.catch(e => { if (active) setError(problem(e)); });
    return () => { active = false; };
  }, [invite]);
  if (error) return <p role="alert">{error}</p>;
  if (invite) {
    if (!guest) return <p role="status">Checking invitation…</p>;
    return <>
      <h3>{guest.restaurant}</h3>
      {guest.selected ? <p role="status">{guest.selected} sent to the host for review.</p> : <>
        <p>Choose one portion. The host reviews your choice and approves the final order.</p>
        {!guest.dishes.length && <p>No dishes fit your preferences here.</p>}
        {guest.dishes.map(d => <div className="row" key={d.dish_id}>
          <button disabled={busy} onClick={() => run(async () =>
            setGuest(await api<Guest>("/group/visit", {invite, dish_id: d.dish_id})))}>
            Suggest {d.name} · {money(d.price)}
          </button>
          <small>{d.allergens.join(", ")}</small>
        </div>)}
      </>}
    </>;
  }
  if (!host) return <p role="status">Checking group…</p>;
  if (!host.active) return <>
    <p>Invite up to 12 signed-in friends in your city to suggest one dish each from your restaurant. You review each choice before checkout.</p>
    <button className="primary" disabled={busy} onClick={() => run(async () => {
      const result = await api<{invite: string}>("/group", {});
      setLink(location.origin + "/#join=" + result.invite);
      await refresh();
    })}>Create 30-minute link</button>
  </>;
  return <>
    {link && <label>Share privately with friends
      <input aria-label="Group link" readOnly onFocus={e => e.target.select()} value={link} />
    </label>}
    <p>Refresh to see new choices. Ending the group discards pending suggestions and closes the link.</p>
    <button disabled={busy} onClick={() => run(refresh)}>Refresh choices</button>
    {!host.choices.length && <p>No pending choices.</p>}
    {host.choices.map(({dish_id, request_id, name, price}) =>
      <div className="row" key={request_id}>
        <button disabled={busy} onClick={() => run(async () => {
          await accept({dish_id, request_id});
          await refresh();
        })}>Add {name} · {money(price)}</button>
      </div>)}
    <button disabled={busy} onClick={() => run(async () => {
      await api("/group", undefined, "DELETE");
      setLink("");
      await refresh();
    })}>End group</button>
  </>;
}
