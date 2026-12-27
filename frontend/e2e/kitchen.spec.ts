import { test, expect, type Page } from "@playwright/test";
const button = (p: Page, name: string | RegExp) =>
  p.getByRole("button", { name, exact: typeof name === "string" });
const click = async (p: Page, name: string | RegExp) =>
  button(p, name).first().click();
const ready = async (p: Page) => {
  await expect(p.locator(".progress")).toHaveCount(0);
};
async function signup(p: Page, id: string, manual = false) {
  await p.goto(manual ? "http://127.0.0.1:8732/" : "/");
  await click(p, "Create an account");
  await p.getByLabel("Email").fill(id + "@example.test");
  await p.getByLabel("Password", {exact:true}).fill("only for local testing");
  await p.getByLabel("Confirm password").fill("only for local testing");
  await click(p, "Create account");
  await expect(
    p.getByText(manual ? /Manual search/ : /Test adapter/),
  ).toBeVisible();
  await ready(p);
  await expect(button(p, /Add .*D1003/)).toBeVisible();
}
async function ask(p: Page, s: string) {
  const input = p.getByLabel("Ask Genie");
  await input.fill(s);
  await input.press("Enter");
  await expect(input).toHaveValue("");
  await ready(p);
}
test("responsive kitchen, keyboard, loading, recovery, history and cancellation", async ({
  page: p,
}, info) => {
  await p.setViewportSize({width: 390, height: 844});
  await p.goto("http://127.0.0.1:8732/");
  await expect(button(p, "Create an account")).toBeInViewport();
  await p.screenshot({path: "../.local/p4-welcome.png"});
  await click(p, "Create an account");
  await expect(p.getByLabel("Diet").getByText("Non-vegetarian")).toHaveCount(1);
  await p.screenshot({path: "../.local/p4-signup.png", fullPage: true});
  await signup(p, "manual", true);
  for (const [width, height] of [
    [1440, 900],
    [1366, 768],
    [1280, 800],
    [1024, 768],
    [920, 700],
    [768, 1024],
    [375, 812],
    [390, 844],
    [320, 640],
    [320, 360],
  ]) {
    await p.setViewportSize({ width, height });
    await expect
      .poll(() => p.evaluate(() => document.documentElement.scrollWidth))
      .toBeLessThanOrEqual(width);
    for (const loc of [
      p.locator(".bar"),
      button(p, /Bag ·/),
      button(p, "Jeera Rice"),
    ])
      await expect(loc).toBeInViewport();
    if (height >= 640) await expect(button(p, /Add .*D1003/)).toBeInViewport();
    if ([320, 1440].includes(width))
      await p.screenshot({
        path: info.outputPath(width + "-" + height + ".png"),
      });
  }
  await p.setViewportSize({ width: 390, height: 844 });
  await click(p, "Dark theme");
  await p.reload();
  await expect(button(p, "Light theme")).toBeVisible();
  await p.route("**/api/cart/items", (route) => route.abort(), { times: 1 });
  await click(p, /Add .*D1003/);
  await expect(p.getByRole("alert")).toBeVisible();
  await click(p, "Refresh bag & menu");
  await ready(p);
  let release: () => void;
  const gate = new Promise<void>((r) => (release = r));
  await p.route(
    "**/api/cart/items",
    async (route) => {
      await gate;
      await route.continue();
    },
    { times: 1 },
  );
  await click(p, /Add .*D1003/);
  await expect(p.locator(".progress")).toBeVisible();
  await expect(button(p, "Jeera Rice")).toBeDisabled();
  release!();
  await expect(button(p, "Bag · 1")).toBeVisible();
  await expect(p.getByLabel("Search dishes")).toBeFocused();
  await click(p, "Bag · 1");
  await click(p, "Increase Kadai Paneer");
  await expect(p.getByRole("dialog")).toContainText("₹456");
  await click(p, "Review order");
  await expect(p.getByRole("heading", { name: "Review order" })).toBeFocused();
  const restaurant = await p.locator('select[aria-label="Restaurant"] option:checked').textContent();
  await expect(p.getByRole("dialog").getByRole("heading", {level: 3})).toHaveText(restaurant!.split(" · ")[0]);
  await p.screenshot({path: "../.local/p4-review.png"});
  await p.keyboard.press("Tab");
  await expect(button(p, "Close")).toBeFocused();
  await p.keyboard.press("Shift+Tab");
  await expect(button(p, "Back to bag")).toBeFocused();
  await p.keyboard.press("Enter");
  await expect(p.getByRole("heading", { name: "Your bag" })).toBeVisible();
  await p.keyboard.press("Escape");
  await expect(p.getByRole("dialog")).toHaveCount(0);
  await click(p, "Bag · 2");
  await click(p, "Review order");
  await click(p, /Place order · ₹456/);
  p.once("dialog", d => d.dismiss());
  await click(p, "Cancel order");
  await expect(button(p, "Cancel order")).toBeVisible();
  p.once("dialog", d => d.accept());
  await click(p, "Cancel order");
  await expect(p.getByText(/CANCELLED/)).toBeVisible();
  await click(p, "All orders");
  await expect(button(p, /Add again/)).toBeVisible();
  await p.keyboard.press("Escape");
  await click(p, "Preferences");
  await p.getByLabel("Edit simulated delivery point").check();
  await p.getByLabel("Latitude").fill("18.51");
  await p.getByLabel("Longitude").fill("73.85");
  await p.getByLabel("dairy").check();
  await click(p, "Save preferences");
  await ready(p);
  await click(p, "Orders");
  await click(p, /Add again/);
  await expect(p.getByRole("alert")).toBeVisible();
  await p.keyboard.press("Escape");
  await ready(p);
  await click(p, "Preferences");
  await p.getByLabel("Edit simulated delivery point").check();
  await expect(p.getByLabel("Latitude")).toHaveValue("18.51");
  await expect(p.getByLabel("Longitude")).toHaveValue("73.85");
  await p.getByRole("combobox", {name:"City", exact:true}).selectOption("Mumbai");
  await expect(p.getByLabel("Latitude")).toHaveCount(0);
  await click(p, "Sign out");
  await p.getByLabel("Email").fill("manual@example.test");
  await p.getByLabel("Password", {exact:true}).fill("only for local testing");
  await click(p, "Sign in");
  await expect(button(p, "Bag · 0")).toBeVisible();
});
test("MCP recommendation, no match, persistent conflict and removal", async ({
  page: p,
}) => {
  await signup(p, "rules");
  await ask(p, "Egg fried rice please");
  await expect(p.getByText(/No matches/)).toBeVisible();
  await expect(p.getByLabel("Ask Genie")).toBeFocused();
  await ask(p, "Kadai Paneer please");
  await expect(p.locator("article").first()).toContainText("Kadai Paneer");
  await p.locator("summary").click();
  await expect(p.getByText("find_dishes · complete").first()).toBeVisible();
  await ask(p, "add D1003");
  await ask(p, "No dairy");
  await expect(p.locator("aside .warn")).toContainText("Kadai Paneer");
  await click(p, "Full menu");
  await p.reload();
  await expect(button(p, "Bag · 1")).toBeVisible();
  await ready(p);
  await click(p, "Bag · 1");
  await expect(button(p, "Review order")).toBeDisabled();
  await click(p, "Remove Kadai Paneer");
  await expect(p.getByText("Your bag is empty.")).toBeVisible();
});
test("mobile chat, corrected approval, explicit second stage and back", async ({
  page: p,
}) => {
  await p.setViewportSize({ width: 320, height: 640 });
  await signup(p, "high");
  await ask(p, "add D1003");
  await ask(p, "Review");
  await expect(button(p, /Place order · ₹228/)).toBeVisible();
  await p.keyboard.press("Escape");
  await ask(p, "haan, lekin do kar do");
  await expect(button(p, /Place order · ₹456/)).toBeVisible();
  await p.getByRole("dialog").getByText("Stop checkout").click();
  await ready(p);
  await expect(button(p, "Stop checkout")).toBeInViewport();
  await ask(p, "make it 9");
  await ask(p, "Review");
  await click(p, /Approve total · ₹2,052/);
  await expect(button(p, /Confirm again/)).toBeVisible();
  await click(p, "Back to review");
  await click(p, /Approve total/);
  await click(p, /Confirm again/);
  await expect(p.getByText(/PLACED ·/)).toBeVisible();
  await click(p, "All orders");
  await expect(button(p, "Track order")).toHaveCount(1);
});
test("stale quote after a second tab edits, fresh review and double approval", async ({
  page: p,
  context,
}) => {
  await signup(p, "stale");
  await ask(p, "add D1003");
  await ask(p, "Review");
  const second = await context.newPage();
  await second.goto("/");
  await expect(button(second, "Bag · 1")).toBeVisible();
  await ready(second);
  await click(second, "Bag · 1");
  await click(second, "Increase Kadai Paneer");
  await expect(second.getByRole("dialog")).toContainText("₹456");
  await click(p, /Place order · ₹228/);
  await expect(p.getByRole("alert")).toContainText(/changed|approval/i);
  await ready(p);
  await p.keyboard.press("Escape");
  await expect(p.getByRole("dialog")).toHaveCount(0);
  await expect(button(p, "Bag · 2")).toBeVisible();
  await ask(p, "make it 9");
  await ask(p, "Review");
  await click(p, /Approve total/);
  await click(p, /Confirm again/);
  await expect(p.getByText(/PLACED ·/)).toBeVisible();
  await click(p, "All orders");
  await expect(button(p, "Track order")).toHaveCount(1);
});
test.describe("200% equivalent reflow", () => {
  test.use({
    viewport: { width: 320, height: 360 },
    deviceScaleFactor: 2,
    hasTouch: true,
  });
  test("short viewport, recovery after adapter error and manual search", async ({
    page: p,
  }) => {
    await signup(p, "short");
    await ask(p, "unsupported fixture");
    await expect(p.getByRole("alert")).toBeVisible();
    await p.getByLabel("Ask Genie").focus();
    await expect(p.getByLabel("Ask Genie")).toBeInViewport();
    await expect(button(p, "Bag · 0")).toBeInViewport();
    await click(p, "Full menu");
    await click(p, /Add .*D1003/);
    await ready(p);
    await click(p, "Bag · 1");
    await click(p, "Review order");
    await expect(button(p, /Place order · ₹228/)).toBeVisible();
    await expect
      .poll(() =>
        p.locator("dialog").evaluate((d) => d.scrollWidth <= d.clientWidth),
      )
      .toBeTruthy();
  });
});

test("quick commands complete an approved mobile checkout with inference off", async ({ page: p }) => {
  await p.setViewportSize({ width: 390, height: 844 });
  await signup(p, "quick-commands", true);
  await click(p, "Use quick commands");
  await expect(p.getByText(/Quick commands · No live AI/)).toBeVisible();
  const input = p.getByLabel("Enter a quick command");
  await expect(input).toBeFocused();
  for (const text of ["What's the price of D1003?", "Add the dish you recommended", "Actually, make it two"]) {
    await input.fill(text);
    await input.press("Enter");
    await expect(input).toHaveValue("");
    await ready(p);
  }
  await expect(button(p, "Bag · 2")).toBeVisible();
  await p.getByText(/Activity ·/).click();
  await expect(p.getByText("set_cart_quantity · complete")).toBeVisible();
  await click(p, "Review");
  await expect(p.getByRole("dialog")).toContainText("₹456");
  await click(p, /Place order · ₹456/);
  await expect(p.getByText(/PLACED ·/)).toBeVisible();
  await p.keyboard.press("Escape");
  const updates = p.getByRole("status", { name: "Order updates" });
  await expect(updates).toContainText(/PLACED|ACCEPTED/);
  await click(p, "My usual");
  await expect(p.getByText(/from your past orders/)).toBeVisible();
  await expect(button(p, "Bag · 0")).toBeVisible();
  await expect(button(p, "Send")).toBeEnabled();
  await expect(button(p, "Try something different")).toBeVisible();
  await click(p, "Show my last order");
  await expect(input).toHaveValue("");
  await ready(p);
  await expect(p.getByText(/from your past orders/)).toHaveCount(2);
  await expect(button(p, "Bag · 0")).toBeVisible();
  await expect(updates).toContainText("ACCEPTED", {timeout: 17000});
  await click(p, "Cheaper than my usual");
  await expect(p.getByText(/Looking below ₹228.00 per portion/)).toBeVisible();
  await ready(p);
  await expect(button(p, "Bag · 0")).toBeVisible();
  await click(p, "Use menu search");
  await expect(p.getByLabel("Search dishes")).toBeFocused();
  await p.reload();
  await click(p, "Orders");
  const history = p.getByRole("dialog");
  await expect(history).toContainText("₹456");
  await expect(history).toContainText("ACCEPTED");
  await p.route("**/api/orders/*/events", route => route.fulfill({status: 503}), {times: 1});
  await click(p, "Track order");
  await expect(button(p, "Retry tracking")).toBeVisible();
  await click(p, "Retry tracking");
  await expect(history.locator("li").filter({hasText:"ACCEPTED"})).toHaveCount(1);
  await expect(history).toContainText("Estimated delivery");
});

test("time suggestions and controlled dictation preserve user control", async ({page: p}) => {
  // Fixture exercises the editor boundary. It cannot certify microphone recognition.
  await p.addInitScript(() => {
    class SpeechFixture {
      start() { Object.assign(window, { activeSpeech: this }); }
      abort() {}
    }
    Object.assign(window, { SpeechRecognition: SpeechFixture });
    window.speechSynthesis.speak = speech => { document.body.dataset.spoken = speech.text; };
    window.speechSynthesis.cancel = () => { delete document.body.dataset.spoken; };
  });
  await signup(p, "voice-control");
  await click(p, "Suggest for now");
  await expect(p.getByText(/time in India/)).toBeVisible();
  await ready(p);
  const input = p.getByLabel("Ask Genie");
  await click(p, "Read reply aloud");
  await expect(p.locator("body")).toHaveAttribute("data-spoken", /time in India/);
  await click(p, "Stop reading");
  await expect(p.locator("body")).not.toHaveAttribute("data-spoken");
  const dictate = () => click(p, "Dictate an editable message");
  const finish = () => p.evaluate(() => {
    const mic = (window as unknown as {activeSpeech: SpeechRecognitionFixture}).activeSpeech;
    mic.onresult({results: [[{transcript:"Paneer"}]]});
    mic.onend();
  });
  await input.fill("Show");
  await click(p, "Read reply aloud");
  await dictate();
  await expect(button(p, "Read reply aloud")).toBeVisible();
  await expect(p.locator("body")).not.toHaveAttribute("data-spoken");
  await finish();
  await expect(input).toHaveValue("Show Paneer");
  await expect(p.getByText("You · Show Paneer")).toHaveCount(0);
  await dictate();
  await click(p, "Read reply aloud");
  await finish();
  await expect(input).toHaveValue("Show Paneer");
  await click(p, "Stop reading");
  await dictate();
  await input.fill("Manual edit");
  await finish();
  await expect(input).toHaveValue("Manual edit");
  await p.setViewportSize({width: 320, height: 640});
  await input.fill("Find");
  await dictate();
  const alternatives = (final: boolean) => p.evaluate(isFinal => {
    const mic = (window as unknown as {activeSpeech: SpeechRecognitionFixture}).activeSpeech;
    mic.onresult({results: [Object.assign(
      [{transcript: "some oats"}, {transcript: "samosa"}, {transcript: "samosa"}], {isFinal}
    )]});
  }, final);
  await alternatives(false);
  await expect(p.getByText(/Hearing.*some oats/)).toBeVisible();
  await expect(input).toHaveValue("Find");
  await alternatives(true);
  await expect(input).toHaveValue("Find some oats");
  await expect(button(p, "samosa")).toHaveCount(1);
  await expect(button(p, "samosa")).toBeInViewport();
  await click(p, "samosa");
  await expect(input).toHaveValue("Find samosa");
  await expect(p.getByText("You · Find samosa")).toHaveCount(0);
  await dictate();
  await alternatives(true);
  await input.fill("Manual edit");
  await expect(p.getByRole("group", {name: "Alternative transcripts"})).toHaveCount(0);
  await dictate();
  await click(p, "Stop dictation");
  await finish();
  await expect(input).toHaveValue("Manual edit");
  await dictate();
  await p.evaluate(() => (window as unknown as {activeSpeech: SpeechRecognitionFixture}).activeSpeech.onerror());
  await expect(p.getByText("Voice unavailable. Please type.")).toBeVisible();
  for (const [code, notice] of [
    ["network", "Can't reach the speech service"],
    ["not-allowed", "Check site and device microphone permissions"],
    ["no-speech", "No speech detected"],
    ["audio-capture", "Check the selected input device"],
    ["service-not-allowed", "Speech service blocked"],
  ]) {
    await dictate();
    await p.evaluate(error => {
      const mic = (window as unknown as {activeSpeech: SpeechRecognitionFixture}).activeSpeech;
      mic.onerror({error});
      mic.onend();
    }, code);
    await expect(p.getByText(notice)).toBeVisible();
    await expect(input).toHaveValue("Manual edit");
  }
  await expect(input).toHaveValue("Manual edit");
  await ask(p, "Kadai Paneer please");
  await expect(button(p, "Bag · 0")).toBeVisible();
});

type SpeechRecognitionFixture = {
  onresult: (value: {results: {transcript: string}[][]}) => void;
  onerror: (event?: {error: string}) => void;
  onend: () => void;
};

test("friends suggest and only the host adds to the bag", async ({page: host, browser}) => {
  await signup(host, "group-host");
  await click(host, /Add .*D1003/);
  await ready(host);
  await click(host, "Bag · 1");
  await click(host, "Group order");
  await click(host, "Create 30-minute link");
  const link = await host.getByLabel("Group link").inputValue();
  const guest = await browser.newPage({baseURL: new URL(link).origin});
  try {
    await signup(guest, "group-guest");
    await guest.goto(link);
    await click(guest, /Suggest Kadai Paneer/);
    await expect(guest.getByText(/sent to the host/)).toBeVisible();
    await click(host, "Refresh choices");
    await click(host, /Add Kadai Paneer ·/);
    await expect(host.getByText("No pending choices.")).toBeVisible();
    await click(host, "End group");
    await expect(button(host, "Create 30-minute link")).toBeVisible();
    await host.keyboard.press("Escape");
    await expect(button(host, "Bag · 2")).toBeVisible();
  } finally {
    await guest.close();
  }
});

test("new password confirmation and visibility", async ({ page: p }) => {
  await p.goto("/");
  await click(p, "Create an account");
  const password = p.getByLabel("Password", { exact: true });
  await password.fill(" Trial88!");
  await expect(p.getByText("Remove spaces at the start or end.")).toBeVisible();
  await password.fill("Trial88!");
  await click(p, "Show password");
  await expect(password).toHaveAttribute("type", "text");
  await expect(p.getByText("Passwords must match.")).toBeVisible();
  await p.getByLabel("Confirm password").fill("Trial88!");
  await expect(p.getByText("Passwords match")).toBeVisible();
});

test("assistant credential is shown once and revocation persists", async ({page: p}) => {
  await p.setViewportSize({width:390,height:844});
  await signup(p, "access", true);
  await click(p, "Preferences");
  const section = p.getByText("Connect an MCP assistant");
  await section.click();
  await expect(p.getByText("No active personal tokens.")).toBeVisible();
  await click(p, "Create personal token");
  const secret = p.getByLabel("New personal token");
  await expect(secret).toHaveAttribute("type", "password");
  expect((await secret.inputValue()).length).toBeGreaterThan(30);
  await section.click();
  await expect(secret).toHaveCount(0);
  await section.click();
  await expect(button(p, "Revoke access")).toBeEnabled();
  await expect(secret).toHaveCount(0);
  p.once("dialog", d => d.accept());
  await click(p, "Revoke access");
  await expect(p.getByText("No active personal tokens.")).toBeVisible();
  await click(p, "Refresh access");
  await expect(p.getByText("No active personal tokens.")).toBeVisible();
});

test("discovery filters, theme matrix and collapsible conversation", async ({page:p}) => {
  test.setTimeout(90000);
  await p.setViewportSize({ width:390,height:844 });
  const root = await p.request.get("/");
  expect(root.headers()["content-security-policy"]).toContain("frame-ancestors 'none'");
  expect(root.headers()["referrer-policy"]).toBe("no-referrer");
  await signup(p, "phase4");
  const icon = await p.locator('link[rel="icon"]').getAttribute("href");
  expect((await p.request.get(icon!)).headers()["content-type"]).toContain("image/");
  await button(p, "Preferences").focus();
  await p.keyboard.press("Enter");
  await expect(p.getByRole("dialog")).toBeVisible();
  await p.keyboard.press("Escape");
  await expect(button(p, "Preferences")).toBeFocused();
  await expect(p.locator(".place-info")).toContainText(/Open.*★.*min/);
  for (const theme of ["light","dark"]) {
    if (theme === "dark") await click(p,"Dark theme");
    for (const width of [320,390,768,1280,1536]) {
      await p.setViewportSize({width,height:width===320?640:900});
      await expect.poll(()=>p.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      await p.screenshot({path:"../.local/p4-"+theme+"-"+width+".png"});
    }
  }
  await click(p, "Fastest first");
  await expect(button(p, "Reset sort")).toHaveAttribute("aria-pressed", "true");
  await click(p, "Reset sort");
  await p.getByLabel("Filter this menu").fill("nonexistent meal");
  await expect(p.getByText(/No dishes match/)).toBeVisible();
  await click(p,"Clear filter");
  await expect(button(p,/Add .*D1003/)).toBeVisible();
  await p.setViewportSize({width:390,height:844});
  await ask(p,"Kadai Paneer please");
  await click(p,"Hide suggestions");
  await expect(button(p,"Show suggestions")).toHaveAttribute("aria-expanded","false");
  await expect(button(p,"Mild only")).toHaveCount(0);
  await p.screenshot({path:"../.local/p4-chat.png"});
  await click(p,"Show suggestions");
  await expect(button(p,"Mild only")).toBeVisible();
});
