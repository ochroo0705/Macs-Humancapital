import { expect, test, type Browser, type Page } from "@playwright/test";
import { DJANGO_URL, WEB_URL, openPath } from "./harness";

// The assistant half of the Ctrl+K panel («Асуух») on the Today page: Django (base.html #assistant-panel, palette.js,
// _ask_row.html) against the React shell (shell/palette AssistantPanel and PaletteResults, shell/AssistantFab, the thread
// in shell/assistant/Thread.tsx). Step 6a. Read only: the spec types search text and never submits a question (no Enter,
// no send click, no answer is asked for, nothing is saved).
//
// Assistant off (the default demo): neither side shows the «Асуух» row (`[data-palette-ask]`), the floating button
// (`[data-assistant-fab]`) or the send button (`[data-assistant-send]`). Known difference: Django keeps its «Шинэ яриа»
// button in the panel header while the assistant is off, React hides it. Recorded in EXPECTED_DIFFS («Step 6a»).
//
// Assistant on: the test is skipped when meta.assistant_enabled is false. Both sides: the empty box shows no thread; the
// floating button has aria-label «Асуух» and its aria-expanded follows the panel; the composer placeholder is
// «Хайх эсвэл асуух…»; typing «Болд» gives the «Асуух: «Болд»» row first, selected, with the second line
// «Enter дарж хариулт авна»; the panel and the ask row sit at the same place and size (within BOX_TOLERANCE_PX).
//
// Each check runs the same steps on both sides, each side in its own browser context, signed in, on the Today page, at
// 1280 and 375 px, light and dark.

const VIEWPORTS = [
  { width: 1280, height: 800 },
  { width: 375, height: 812 },
] as const;
const THEMES = ["light", "dark"] as const;
type Theme = (typeof THEMES)[number];
type Viewport = { width: number; height: number };

const TODAY = "/employees/today/";
// The panel's own enter animation (React) and its settle time before the boxes are read, as in reports-popups.spec.ts.
const SETTLE_MS = 400;
// Pixels allowed between the two sides for a box edge or size. The layout is the same CSS on both, so a larger gap is a
// real difference.
const BOX_TOLERANCE_PX = 2;

const PANEL = "[data-assistant-panel]";
const BOX = "[data-assistant-panel] [data-palette-input]";
const RESULTS = "[data-palette-results]";
const TOP_BUTTON = "header [data-palette-open]";
const FAB = "[data-assistant-fab]";
const ASK = "[data-palette-ask]";
const SEND = "[data-assistant-send]";
const NEW_THREAD = "[data-assistant-new]";
const CLOSE = "[data-assistant-close]";
const THREAD_ITEMS = "[data-assistant-thread] > *";
// A result row that only the «орон» search gives (the same row palette.spec.ts waits for).
const ORON_ROW = "Жагсаалт · Орон байрны нөхцөл";

const PLACEHOLDER = "Хайх эсвэл асуух…";
const ASK_TITLE = "Асуух: «Болд»";
const ASK_HINT = "Enter дарж хариулт авна";

type Box = { x: number; y: number; width: number; height: number };
type AskRow = { lines: string[]; first: boolean; selected: string | null };
type Meta = { assistant_enabled?: boolean };

// Signs in like palette.spec.ts (the same steps): the Django login page has a password-toggle button, so the submit button
// is picked without type="button".
async function signIn(page: Page, base: string): Promise<void> {
  const username = process.env.PARITY_USER;
  const password = process.env.PARITY_PASSWORD;
  if (!username || !password) {
    throw new Error("Set PARITY_USER and PARITY_PASSWORD (a demo account) before running the parity specs.");
  }
  await page.waitForURL((url) => url.pathname.startsWith("/login"));
  await page.locator("#id_username").fill(username);
  await page.locator("#id_password").fill(password);
  await page.locator('form button:not([type="button"])').click();
  await page.waitForURL((url) => url.origin === base && !url.pathname.startsWith("/login"));
}

// Runs `run` on one side: a fresh context at the given size and theme (motion allowed), signed in, on the Today page.
async function onSide<T>(
  browser: Browser,
  base: string,
  viewport: Viewport,
  theme: Theme,
  run: (page: Page) => Promise<T>,
): Promise<T> {
  const context = await browser.newContext({ viewport, colorScheme: theme, reducedMotion: "no-preference" });
  try {
    // Both Django and React read localStorage "theme" before first paint (the harness does the same).
    await context.addInitScript((value: string) => {
      try {
        localStorage.setItem("theme", value);
      } catch {
        // Storage blocked: the page falls back to the system setting (colorScheme above).
      }
    }, theme);
    const page = await context.newPage();
    await page.goto(base + TODAY);
    await signIn(page, base);
    await openPath(page, TODAY);
    return await run(page);
  } finally {
    await context.close();
  }
}

// meta.assistant_enabled, read on both origins with the signed-in session. Both must agree (one database). Read once.
let assistantCache: Promise<boolean> | null = null;
function assistantEnabled(browser: Browser): Promise<boolean> {
  assistantCache ??= (async () => {
    const read = (base: string) =>
      onSide(browser, base, VIEWPORTS[0], "light", async (page) => {
        const res = await page.request.get(`${base}/api/v1/meta`);
        expect(res.ok(), `${base}/api/v1/meta answers`).toBe(true);
        const meta = (await res.json()) as Meta;
        return meta.assistant_enabled === true;
      });
    const django = await read(DJANGO_URL);
    const web = await read(WEB_URL);
    expect(web, "assistant_enabled is the same on Django and React").toBe(django);
    return django;
  })();
  return assistantCache;
}

// The panel's box and the ask row's box, read after the settle time.
async function boxOf(page: Page, selector: string): Promise<Box> {
  const box = await page.locator(selector).first().boundingBox();
  if (!box) throw new Error(`No box for ${selector}`);
  return { x: Math.round(box.x), y: Math.round(box.y), width: Math.round(box.width), height: Math.round(box.height) };
}

// The ask row's lines (its two text blocks) and whether it is the first result row and the selected one.
async function askRowOf(page: Page): Promise<AskRow> {
  return page.locator(`${RESULTS} ${ASK}`).evaluate((row) => {
    const norm = (s: string | null | undefined) => (s ?? "").replace(/\s+/g, " ").trim();
    const items = Array.from(row.closest("[data-palette-results]")?.querySelectorAll("[data-palette-item]") ?? []);
    return {
      lines: Array.from(row.querySelectorAll("span.block")).map((el) => norm(el.textContent)),
      first: items[0] === row,
      selected: row.getAttribute("aria-selected"),
    };
  });
}

// Compares two boxes field by field, within BOX_TOLERANCE_PX.
function expectClose(label: string, django: Box, web: Box): void {
  for (const field of ["x", "y", "width", "height"] as const) {
    expect(Math.abs(web[field] - django[field]), `${label}: ${field} (django ${django[field]}, web ${web[field]})`).toBeLessThanOrEqual(
      BOX_TOLERANCE_PX,
    );
  }
}

// Opens the panel from the top bar and waits until it shows. Used by the checks that need it open.
async function openFromTopBar(page: Page): Promise<void> {
  await expect(page.locator(PANEL)).toBeHidden();
  await page.locator(TOP_BUTTON).first().click();
  await expect(page.locator(PANEL)).toBeVisible();
}

test.describe("assistant panel at 1280 and 375 px, light and dark", () => {
  // Each check signs in on both sides (two full logins and page loads), so it needs more than the 30 s default.
  test.setTimeout(180_000);

  for (const viewport of VIEWPORTS) {
    for (const theme of THEMES) {
      const label = `${viewport.width}px ${theme}`;

      test(`assistant off: no ask row, floating button or send button (${label})`, async ({ browser }) => {
        test.skip(await assistantEnabled(browser), "the assistant is on: these checks are for the assistant off");

        const read = (base: string) =>
          onSide(browser, base, viewport, theme, async (page) => {
            await openFromTopBar(page);
            await page.locator(BOX).fill("орон");
            // Wait for a result row, so the search has answered before the absence is read.
            await expect(
              page.locator(`${RESULTS} [data-palette-item]`).filter({ hasText: ORON_ROW }).first(),
            ).toBeVisible();
            return {
              askRows: await page.locator(`${RESULTS} ${ASK}`).count(),
              fab: await page.locator(FAB).count(),
              send: await page.locator(SEND).count(),
              newThread: await page.locator(`${PANEL} ${NEW_THREAD}`).count(),
            };
          });
        const django = await read(DJANGO_URL);
        const web = await read(WEB_URL);

        // Known difference (EXPECTED_DIFFS, Step 6a): Django keeps the «Шинэ яриа» button in the header with the assistant
        // off. If that changes, update this expectation and the EXPECTED_DIFFS entry.
        expect(django, "Django, assistant off").toEqual({ askRows: 0, fab: 0, send: 0, newThread: 1 });
        expect(web, "React, assistant off").toEqual({ askRows: 0, fab: 0, send: 0, newThread: 0 });
      });

      test(`assistant on: row, thread, button and placeholder match (${label})`, async ({ browser }) => {
        test.skip(!(await assistantEnabled(browser)), "the assistant is off (meta.assistant_enabled is false)");

        const read = (base: string) =>
          onSide(browser, base, viewport, theme, async (page) => {
            // The floating button: closed panel, label and aria-expanded; a click opens the panel and turns it true.
            await expect(page.locator(PANEL)).toBeHidden();
            const fab = page.locator(FAB);
            await expect(fab).toHaveAttribute("aria-label", "Асуух");
            const fabClosed = await fab.getAttribute("aria-expanded");
            await fab.click();
            await expect(page.locator(PANEL)).toBeVisible();
            await expect(fab).toHaveAttribute("aria-expanded", "true");
            const fabOpen = await fab.getAttribute("aria-expanded");
            await page.locator(`${PANEL} ${CLOSE}`).click();
            await expect(page.locator(PANEL)).toBeHidden();
            const fabAfterClose = await fab.getAttribute("aria-expanded");

            // The top bar opens the panel for the rest of the checks.
            await openFromTopBar(page);
            await page.waitForTimeout(SETTLE_MS);

            // The empty box: no thread (Django's thread container is empty, React draws no thread).
            const threadItems = await page.locator(`${PANEL} ${THREAD_ITEMS}`).count();
            const placeholder = await page.locator(BOX).getAttribute("placeholder");
            const sendBeforeTyping = await page.locator(SEND).isDisabled();
            const panelBox = await boxOf(page, PANEL);

            // Typing «Болд»: the ask row is first and selected. Nothing is sent.
            await page.locator(BOX).fill("Болд");
            await expect(page.locator(`${RESULTS} ${ASK}`)).toBeVisible();
            await page.waitForTimeout(SETTLE_MS);
            const askRow = await askRowOf(page);
            const askBox = await boxOf(page, `${RESULTS} ${ASK}`);
            const sendAfterTyping = await page.locator(SEND).isDisabled();

            return {
              fabLabel: await fab.getAttribute("aria-label"),
              fabClosed,
              fabOpen,
              fabAfterClose,
              threadItems,
              placeholder,
              sendBeforeTyping,
              sendAfterTyping,
              askRow,
              panelBox,
              askBox,
              panelRelative: { x: askBox.x - panelBox.x, y: askBox.y - panelBox.y },
            };
          });
        const django = await read(DJANGO_URL);
        const web = await read(WEB_URL);

        // The same text, state and order on both sides.
        expect(web.fabLabel, "floating button label").toBe(django.fabLabel);
        expect(web.fabClosed, "floating button aria-expanded, panel closed").toBe("false");
        expect(django.fabClosed, "floating button aria-expanded, panel closed (django)").toBe("false");
        expect(web.fabOpen, "floating button aria-expanded, panel open").toBe("true");
        expect(django.fabOpen, "floating button aria-expanded, panel open (django)").toBe("true");
        expect(web.fabAfterClose, "floating button aria-expanded after close").toBe("false");
        expect(django.fabAfterClose, "floating button aria-expanded after close (django)").toBe("false");
        expect(web.threadItems, "React: no thread for an empty box").toBe(0);
        expect(django.threadItems, "Django: no thread for an empty box").toBe(0);
        expect(web.placeholder, "composer placeholder").toBe(PLACEHOLDER);
        expect(django.placeholder, "composer placeholder (django)").toBe(PLACEHOLDER);
        expect(web.sendBeforeTyping, "send button disabled on an empty box").toBe(true);
        expect(django.sendBeforeTyping, "send button disabled on an empty box (django)").toBe(true);
        expect(web.sendAfterTyping, "send button enabled once there is text").toBe(false);
        expect(django.sendAfterTyping, "send button enabled once there is text (django)").toBe(false);

        expect(web.askRow.lines, "React: ask row lines").toEqual([ASK_TITLE, ASK_HINT]);
        expect(django.askRow.lines, "Django: ask row lines").toEqual([ASK_TITLE, ASK_HINT]);
        expect(web.askRow.first, "React: ask row is the first row").toBe(true);
        expect(django.askRow.first, "Django: ask row is the first row").toBe(true);
        expect(web.askRow.selected, "React: ask row is selected").toBe("true");
        expect(django.askRow.selected, "Django: ask row is selected").toBe("true");

        expectClose("panel box", django.panelBox, web.panelBox);
        expectClose("ask row box", django.askBox, web.askBox);
        expectClose("ask row position in the panel", { ...django.askBox, ...django.panelRelative }, {
          ...web.askBox,
          ...web.panelRelative,
        });
      });
    }
  }
});
