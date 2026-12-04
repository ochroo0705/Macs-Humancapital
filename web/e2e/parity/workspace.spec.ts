import { inflateRawSync } from "node:zlib";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { bothSides, DJANGO_URL, login, openPath, parity, WEB_URL, type ParityOptions, type Step } from "./harness";

// Assistant workspace, step 6b (read side): Django's workspace and saved-table pages (assistant/ws_views.py,
// saved_views.py) against the React pages (screens/workspace/WorkspacePage.tsx, saved/SavedListPage.tsx, saved/SavedPage.tsx).
// Same address on both sides, run as `hr` (the demo user). Not strictly read-only: visiting a tab address that carries
// any of page, sort, f, cols or group writes the tab version's remembered tool settings (sort, filter, columns, group),
// on both sides, as Django does. No tab is opened, renamed, closed or saved, no question is asked, no row is deleted, and
// no form is submitted.
//
// Which tab and which saved table: the spec reads the viewer's own lists from the read-only API
// (GET /api/v1/assistant/workspace and /api/v1/assistant/saved, and the first tab's pane for a column name), on the Django
// origin, and navigates both sides to the same address. A viewer with no tab skips the tab checks, and one with no saved
// table skips the saved-table check. The bare /assistant/workspace/ is not used here: Django makes a tab when the viewer
// has none (a write), so it is not a safe read check.
//
// Order independence: every pane scenario passes explicit parameters on both sides. An address with ANY of page, sort, f,
// cols or group is explicit and fully determines the view (the parameters it leaves out mean their empty value), so the
// result does not depend on what an earlier scenario left remembered on the tab. The tab page passes ?page=0, the grouped,
// filtered and sorted ones pass their own parameter, and the page-1 one passes ?page=1. The saved table passes ?page=0 too.
// The last tab scenario (page 1) leaves the demo tab with no sort, filter, columns or group remembered.
//
// The tab page runs at 1280 and 375 px, light and dark, with the same address on both sides for: the plain tab (?page=0), a
// grouped address (group=COL), a filtered address (f=COL|contains|a), a sorted address (sort=COL:asc) and ?page=1. The column
// is the first one the tab's pane offers (column_options), so the same column is used on both sides. The saved list runs
// with ?q=a and ?visibility=private; the first saved table page runs with ?page=0.
//
// Step 6d (outputs): the print pages of a tab and of a saved table (own routes, /assistant/{workspace|saved}/<pk>/print/,
// window.print stubbed), the table with two rows ticked (the bar and the row tint, a UI change only, nothing submitted), and
// the Excel file's header row and first data row, read from each side's own export address (Django's /excel/ link, React's
// /api/v1/ fetch). The file is read here with node:zlib, because web/package.json has no xlsx reader.
//
// Step 6e (chart view, dock, chips): the chart view of a tab with a chart (its toggle both ways, the figure masked, the
// numbers under it compared), the chat dock collapsed, expanded and after keyboard moves, and the follow-up chips of an
// empty tab and of a grouped tab (the strip only: a chip press asks a question, so no spec presses one). Known differences:
// EXPECTED_DIFFS.md «Step 6b: assistant workspace (read side)», «Step 6c», «Step 6d» and «Step 6e».

test.setTimeout(90_000);

type TabRow = { id: number; title: string };
type ListResponse = { tabs: TabRow[]; newest_id: number | null };
type SavedRow = { id: number; name: string };
type SavedListResponse = { rows: SavedRow[] };
type PaneResponse = { column_options: { name: string; label: string }[] };

type Found = {
  tabId: number | null;
  column: string | null;
  savedId: number | null;
  // Step 6e: the first tab with a chart, the first with chat lines and the first with none (null when the viewer has none).
  chartTabId: number | null;
  chatTabId: number | null;
  emptyTabId: number | null;
};
type TabDetail = { chat: { messages: unknown[] } };
type ChartOut = { has_chart: boolean };

// Read once, on the Django origin, by the first side that asks (the Django side always runs first in a step). A
// read-only API: no tab is made here, even when the viewer has none (newest_id is then null).
let found: Promise<Found | null> | null = null;

async function discover(page: Page): Promise<Found | null> {
  found ??= (async () => {
    const origin = new URL(page.url()).origin;
    expect(origin, "the first side read is Django").toBe(new URL(DJANGO_URL).origin);
    const tabs = await page.request.get(`${origin}/api/v1/assistant/workspace`);
    expect(tabs.ok(), "GET /api/v1/assistant/workspace answers").toBe(true);
    const tabList = (await tabs.json()) as ListResponse;
    const tabId = tabList.tabs[0]?.id ?? null;

    let column: string | null = null;
    if (tabId !== null) {
      const pane = await page.request.get(`${origin}/api/v1/assistant/workspace/tabs/${tabId}/table`);
      expect(pane.ok(), "GET the first tab's table answers").toBe(true);
      column = ((await pane.json()) as PaneResponse).column_options[0]?.name ?? null;
    }

    const saved = await page.request.get(`${origin}/api/v1/assistant/saved`);
    expect(saved.ok(), "GET /api/v1/assistant/saved answers").toBe(true);
    const savedId = ((await saved.json()) as SavedListResponse).rows[0]?.id ?? null;

    // Read-only: each tab's detail (its chat lines) and chart. No tab is changed.
    let chartTabId: number | null = null;
    let chatTabId: number | null = null;
    let emptyTabId: number | null = null;
    for (const tab of tabList.tabs) {
      const detail = await page.request.get(`${origin}/api/v1/assistant/workspace/tabs/${tab.id}`);
      expect(detail.ok(), "GET a tab answers").toBe(true);
      const lines = ((await detail.json()) as TabDetail).chat.messages.length;
      if (lines > 0 && chatTabId === null) chatTabId = tab.id;
      if (lines === 0 && emptyTabId === null) emptyTabId = tab.id;
      const chart = await page.request.get(`${origin}/api/v1/assistant/workspace/tabs/${tab.id}/chart`);
      expect(chart.ok(), "GET a tab's chart answers").toBe(true);
      if (chartTabId === null && ((await chart.json()) as ChartOut).has_chart) chartTabId = tab.id;
    }

    if (tabId === null && savedId === null) return null;
    return { tabId, column, savedId, chartTabId, chatTabId, emptyTabId };
  })();
  return found;
}

async function settle(page: Page): Promise<void> {
  await page.waitForLoadState("networkidle");
  await expect(page.locator("h1").first()).toBeVisible();
}

// Visits the address that `pick` builds from what the viewer owns. The address is relative, so each side stays on its
// own origin. Skips the test when the viewer has nothing of that kind.
const TAB_LABELS = new Set([
  "tab page",
  "grouped",
  "filtered",
  "sorted",
  "page 1",
  "ticked",
  "tab print",
  "chart",
  "chart table",
  "dock",
  "starters",
  "grouped chips",
]);

function visitFound(label: string, pick: (f: Found, django: boolean) => string | null): Step {
  return async (page) => {
    test.skip(
      !TAB_LABELS.has(label) ? false : !process.env.PARITY_WORKSPACE_TABS,
      "tab pages differ by known items until steps 6c-6e (save button, chart toggle, dock): set PARITY_WORKSPACE_TABS=1 to compare them anyway",
    );
    const f = await discover(page);
    const django = new URL(page.url()).origin === new URL(DJANGO_URL).origin;
    const path = f ? pick(f, django) : null;
    test.skip(path === null, `${label}: the viewer has no such table yet`);
    await openPath(page, path as string);
    await settle(page);
  };
}

// A fixed address, the same on both sides.
function visit(path: string): Step {
  return async (page) => {
    await openPath(page, path);
    await settle(page);
  };
}

// Django's tab page (`/assistant/workspace/<pk>/`) ignores address parameters and loads its pane by htmx from
// `/assistant/workspace/<pk>/table/`; a plain (non-htmx) visit of that address draws the whole page with the pane for the
// given parameters. React reads the parameters on the tab page itself. So the same view is two addresses.
const tabPath = (id: number, query: string, django: boolean) =>
  django ? `/assistant/workspace/${id}/table/?${query}` : `/assistant/workspace/${id}/?${query}`;

const TAB = (f: Found, django: boolean) => (f.tabId === null ? null : tabPath(f.tabId, "page=0", django));

function tabAddress(query: (column: string) => URLSearchParams): (f: Found, django: boolean) => string | null {
  return (f, django) => {
    if (f.tabId === null || f.column === null) return null;
    return tabPath(f.tabId, query(f.column).toString(), django);
  };
}

// The tab checks. Each one starts on the saved list (read only, both sides) and then goes to its address.
parity("workspace: tab page", "/assistant/saved/", "/assistant/saved/", [visitFound("tab page", TAB)], { signIn: true, clip: "#ws-table-pane" });

parity(
  "workspace: tab grouped by a column",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitFound("grouped", tabAddress((c) => new URLSearchParams({ group: c })))],
  { signIn: true, clip: "#ws-table-pane" },
);

parity(
  "workspace: tab filtered by a column",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitFound("filtered", tabAddress((c) => new URLSearchParams({ f: `${c}|contains|a` })))],
  { signIn: true, clip: "#ws-table-pane" },
);

parity(
  "workspace: tab sorted by a column",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitFound("sorted", tabAddress((c) => new URLSearchParams({ sort: `${c}:asc` })))],
  { signIn: true, clip: "#ws-table-pane" },
);

parity(
  "workspace: tab at page 1",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitFound("page 1", (f, django) => (f.tabId === null ? null : tabPath(f.tabId, "page=1", django)))],
  { signIn: true, clip: "#ws-table-pane" },
);

// Step 6c, the read-only parts of the tab page: the tab strip with its «×» and «Шинэ», the rename menu closed and open, the
// question box, and the save disclosure open. Each check starts from the tab page (visitFound, so PARITY_WORKSPACE_TABS
// gates it like the checks above). Opening a menu or a disclosure is a click that only shows it; no button that writes
// is clicked and no field is filled in. The clip is the element's own box: the open menu and the open save form hang below
// their boxes, so their pixels are not in the comparison and their fields are checked by DOM assertions instead.
// Known differences (the ask pending line, the dock): EXPECTED_DIFFS.md «Step 6c».

const TAB_STRIP = "div:has(> nav[data-ws-tabs])";
const MENU_ROW = "div:has(> details[data-ws-menu])";
const QUESTION_FORM = 'form:has(> input[name="q"][maxlength="500"])';
const SAVE_DISCLOSURE = 'details:has(> summary:has-text("Тайланд хадгалах"))';

function onTab(check?: (page: Page) => Promise<void>): Step {
  const visit = visitFound("tab page", TAB);
  return async (page) => {
    await visit(page);
    await check?.(page);
  };
}

async function expectStripControls(page: Page): Promise<void> {
  await expect(page.getByRole("button", { name: "Шинэ хүснэгт" })).toBeVisible();
  await expect(page.locator('nav[data-ws-tabs] button[aria-label^="Хаах:"]').first()).toBeVisible();
}

async function expectQuestionBox(page: Page): Promise<void> {
  await expect(page.locator(QUESTION_FORM).locator('input[name="q"]')).toBeVisible();
  await expect(page.locator(QUESTION_FORM).getByRole("button", { name: "Илгээх" })).toBeVisible();
}

const openMenu: Step = async (page) => {
  await page.locator("[data-ws-menu] > summary").click();
  await expect(page.locator("#ws-rename-title")).toBeVisible();
  await expect(page.locator("#ws-rename-title")).toHaveAttribute("maxlength", "80");
};

const openSave: Step = async (page) => {
  const summary = page.locator("details > summary", { hasText: "Тайланд хадгалах" });
  test.skip((await summary.count()) === 0, "the tab has no table to save: the save disclosure is not drawn");
  await summary.first().click();
  const open = page.locator("details[open]").filter({ has: page.locator('input[name="visibility"]') });
  await expect(open.locator('input[name="name"]')).toBeVisible();
  await expect(open.locator('input[name="visibility"][value="shared"]')).toBeChecked();
};

parity("workspace: tab strip with × and «Шинэ»", "/assistant/saved/", "/assistant/saved/", [onTab(expectStripControls)], {
  signIn: true,
  clip: TAB_STRIP,
});

parity("workspace: rename menu closed, then open", "/assistant/saved/", "/assistant/saved/", [onTab(), openMenu], {
  signIn: true,
  clip: MENU_ROW,
});

parity("workspace: question box", "/assistant/saved/", "/assistant/saved/", [onTab(expectQuestionBox)], {
  signIn: true,
  clip: QUESTION_FORM,
});

parity("workspace: save disclosure open", "/assistant/saved/", "/assistant/saved/", [onTab(openSave)], {
  signIn: true,
  clip: SAVE_DISCLOSURE,
});

// The saved tables. The list checks use fixed addresses; the table check uses the first saved table the viewer may see.
parity("workspace: saved list searched", "/assistant/saved/?q=a", "/assistant/saved/?q=a", [visit("/assistant/saved/?q=a")], {
  signIn: true,
  // 375px: the shell's menu strip sits at another scroll offset and React hides the empty actions cell that leaves a blank
  // strip under each Django card (EXPECTED_DIFFS «Step 6b»); about 2-3 % of the pixels.
  maxDiffPixelRatio: 0.035,
});

parity(
  "workspace: saved list, private only",
  "/assistant/saved/?visibility=private",
  "/assistant/saved/?visibility=private",
  [visit("/assistant/saved/?visibility=private")],
  { signIn: true },
);

parity(
  "workspace: first saved table",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitFound("saved table", (f) => (f.savedId === null ? null : `/assistant/saved/${f.savedId}/?page=0`))],
  { signIn: true },
);

// Step 6d, the print pages. Each is its own route outside the shell and calls window.print() once on load; the stub keeps
// the dialog from opening during the run. The address is the same on both sides (the page reads it as given).
const stubPrint: Step = async (page) => {
  await page.addInitScript(() => {
    window.print = () => {};
  });
};

function visitPrint(label: string, pick: (f: Found) => string | null): Step {
  const visit = visitFound(label, (f) => pick(f));
  return async (page) => {
    await stubPrint(page);
    await visit(page);
  };
}

parity(
  "workspace: print page of a tab",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitPrint("tab print", (f) => (f.tabId === null ? null : `/assistant/workspace/${f.tabId}/print/?page=0`))],
  { signIn: true },
);

parity(
  "workspace: print page of a saved table",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitPrint("saved print", (f) => (f.savedId === null ? null : `/assistant/saved/${f.savedId}/print/?page=0`))],
  { signIn: true },
);

// The chat dock (#ws-chat-pane) is drawn over the table on both sides. The ticked-rows case compares the table alone, so
// the dock is hidden on both sides here; the dock has its own cases (Step 6e below).
function visitWithoutDock(visitStep: Step): Step {
  return async (page) => {
    await visitStep(page);
    await page.addStyleTag({ content: "#ws-chat-pane{display:none !important}" });
  };
}

// Step 6d, two rows ticked: the first two row boxes are checked (a UI change only; nothing is copied, exported or sent).
// The bar («2 мөр сонгосон») shows and the picked rows take the tint. Skipped when the tab has fewer than two rows.
function tickTwoRows(): Step {
  return async (page) => {
    const boxes = page.locator("input[data-ws-row]");
    test.skip((await boxes.count()) < 2, "the table shows fewer than two rows: nothing to tick");
    await boxes.nth(0).check();
    await boxes.nth(1).check();
    await expect(page.locator(".selection-bar")).toBeVisible();
  };
}

parity(
  "workspace: two rows ticked",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitWithoutDock(visitFound("ticked", TAB)), tickTwoRows()],
  { signIn: true, clip: "#ws-table-pane" },
);

// Step 6d, the Excel file. The header row and the first data row of the first sheet must equal on both sides. Django's
// export is its own link (/assistant/.../excel/), React's is the API route the file is fetched from. The reads use the
// browser context's cookies (page.request), so the viewer is the same on both sides.
type Sheet = { status: number; rows: string[][] };
type Exports = { tab: Sheet | null; saved: Sheet | null };

function unescapeXml(text: string): string {
  return text
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&apos;/g, "'")
    .replace(/&#(\d+);/g, (_, code: string) => String.fromCodePoint(Number(code)))
    .replace(/&amp;/g, "&");
}

// The entries of a zip file, from its central directory (stored and deflated entries only, as an xlsx uses).
function zipEntries(zip: Buffer): Map<string, Buffer> {
  let end = -1;
  for (let i = zip.length - 22; i >= Math.max(0, zip.length - 65557); i--) {
    if (zip.readUInt32LE(i) === 0x06054b50) {
      end = i;
      break;
    }
  }
  if (end < 0) throw new Error("not a zip file");
  const count = zip.readUInt16LE(end + 10);
  let at = zip.readUInt32LE(end + 16);
  const entries = new Map<string, Buffer>();
  for (let n = 0; n < count; n++) {
    const method = zip.readUInt16LE(at + 10);
    const size = zip.readUInt32LE(at + 20);
    const nameLength = zip.readUInt16LE(at + 28);
    const extraLength = zip.readUInt16LE(at + 30);
    const commentLength = zip.readUInt16LE(at + 32);
    const local = zip.readUInt32LE(at + 42);
    const name = zip.toString("utf8", at + 46, at + 46 + nameLength);
    const start = local + 30 + zip.readUInt16LE(local + 26) + zip.readUInt16LE(local + 28);
    const raw = zip.subarray(start, start + size);
    entries.set(name, method === 8 ? inflateRawSync(raw) : Buffer.from(raw));
    at += 46 + nameLength + extraLength + commentLength;
  }
  return entries;
}

// The first `count` rows of the first sheet as text (shared strings and inline strings resolved; numbers as stored).
function firstRows(xlsx: Buffer, count: number): string[][] {
  const entries = zipEntries(xlsx);
  const part = (name: string) => entries.get(name)?.toString("utf8") ?? "";
  const strings = [...part("xl/sharedStrings.xml").matchAll(/<si>([\s\S]*?)<\/si>/g)].map((si) =>
    unescapeXml([...si[1].matchAll(/<t[^>]*>([\s\S]*?)<\/t>/g)].map((t) => t[1]).join("")),
  );
  const rows = [...part("xl/worksheets/sheet1.xml").matchAll(/<row\b[^>]*>([\s\S]*?)<\/row>/g)].slice(0, count);
  return rows.map((row) =>
    [...row[1].matchAll(/<c\b([^>]*?)(?:\/>|>([\s\S]*?)<\/c>)/g)].map((cell) => {
      const attributes = cell[1];
      const body = cell[2] ?? "";
      const type = /\bt="([^"]+)"/.exec(attributes)?.[1];
      if (type === "s") return strings[Number(/<v>(\d+)<\/v>/.exec(body)?.[1])] ?? "";
      if (type === "inlineStr") return unescapeXml([...body.matchAll(/<t[^>]*>([\s\S]*?)<\/t>/g)].map((t) => t[1]).join(""));
      return unescapeXml(/<v>([\s\S]*?)<\/v>/.exec(body)?.[1] ?? "");
    }),
  );
}

async function sheetOf(page: Page, path: string): Promise<Sheet> {
  const response = await page.request.get(new URL(path, page.url()).href);
  const status = response.status();
  return { status, rows: response.ok() ? firstRows(await response.body(), 2) : [] };
}

async function exportsOf(page: Page): Promise<Exports | null> {
  const django = new URL(page.url()).origin === new URL(DJANGO_URL).origin;
  const f = await discover(page);
  if (f === null) return null;
  const tab =
    f.tabId === null
      ? null
      : await sheetOf(page, django ? `/assistant/workspace/${f.tabId}/excel/?page=0` : `/api/v1/assistant/workspace/tabs/${f.tabId}/excel?page=0`);
  const saved =
    f.savedId === null
      ? null
      : await sheetOf(page, django ? `/assistant/saved/${f.savedId}/excel/?page=0` : `/api/v1/assistant/saved/${f.savedId}/excel?page=0`);
  return { tab, saved };
}

test("workspace: Excel file, header row and first data row equal on both sides", async ({ browser }) => {
  const sides = await bothSides(browser, "/assistant/saved/", exportsOf);
  test.skip(sides.django === null, "the viewer has no tab and no saved table");
  expect(sides.web, "the Excel export of each side (status, header row, first data row)").toEqual(sides.django);
});

// Step 6e, the chart view. The figure (role img, «График: …») is masked in the pixel checks: a chart drawn by two
// builds is compared by its size and its numbers in the separate test below, not by pixels. The toggle group, the
// numbers under the figure and the pane's layout are compared by pixels. Each check starts from a tab the viewer owns
// that has a chart (visitFound skips when there is none).
const FIGURE = "[role='img'][aria-label^='График:']";
const VIEW_GROUP = "[role='group'][aria-label='Харагдац']";
const CHIPS = "ul[aria-label='Санал болгох асуулт']";
const HISTORY_TOGGLE = "button:has-text('Яриа')";

// The tab's page with the given address parameters. Django's table route draws the whole page with the chat dock, the
// same as the tab page does, so the dock cases use it too.
const chartPath = (f: Found, django: boolean) => (f.chartTabId === null ? null : tabPath(f.chartTabId, "view=chart", django));
const tableViewPath = (f: Found, django: boolean) => (f.chartTabId === null ? null : tabPath(f.chartTabId, "view=table", django));

// Clicks the toggle's link («Хүснэгт» or «График») and waits for the pane to change. Both sides are real links.
function clickView(label: "Хүснэгт" | "График"): Step {
  return async (page) => {
    await page.locator(VIEW_GROUP).getByRole("link", { name: label, exact: true }).click();
    await page.waitForLoadState("networkidle");
  };
}

// The chart view's pixels are compared with the drawing masked (see above).
const CHART_OPTIONS: ParityOptions = { clip: "#ws-table-pane", mask: [FIGURE], signIn: true };

parity("workspace: chart view of a tab with a chart", "/assistant/saved/", "/assistant/saved/", [visitFound("chart", chartPath)], {
  ...CHART_OPTIONS,
});

parity(
  "workspace: chart view, toggled to the table",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitFound("chart", chartPath), clickView("Хүснэгт")],
  { ...CHART_OPTIONS },
);

parity(
  "workspace: table view, toggled to the chart",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitFound("chart table", tableViewPath), clickView("График")],
  { ...CHART_OPTIONS },
);

// The figure's size and the numbers under it, on both sides, at 1280 and 375 px (light). The figure is a drawing, so
// only its box is compared (within 2 px); the numbers are compared as text.
const FIGURE_VIEWPORTS = [
  { width: 1280, height: 800 },
  { width: 375, height: 812 },
] as const;

type FigureFacts = { width: number; height: number; numbers: string[] };

async function figureOn(browser: Browser, base: string, width: number, height: number, path: string): Promise<FigureFacts> {
  const context = await browser.newContext({ viewport: { width, height }, colorScheme: "light", reducedMotion: "no-preference" });
  try {
    const page = await context.newPage();
    await page.goto(base + "/assistant/saved/");
    await login(page, base);
    await openPath(page, path);
    const figure = page.locator(FIGURE).first();
    await expect(figure).toBeVisible();
    // ECharts draws over 300 ms (the animation cap); the box is read once the drawing has settled.
    await page.waitForTimeout(600);
    const box = await figure.boundingBox();
    const numbers = await page
      .locator("#ws-table-pane .ptable tbody tr")
      .evaluateAll((rows) => rows.map((row) => (row.textContent ?? "").replace(/\s+/g, " ").trim()));
    return { width: box?.width ?? 0, height: box?.height ?? 0, numbers };
  } finally {
    await context.close();
  }
}

test("workspace: chart figure size and numbers equal on both sides, at 1280 and 375 px", async ({ browser }) => {
  test.skip(!process.env.PARITY_WORKSPACE_TABS, "tab pages differ by known items until steps 6c-6e: set PARITY_WORKSPACE_TABS=1 to compare them anyway");
  const probe = await browser.newContext({ reducedMotion: "no-preference" });
  let found: Found | null = null;
  try {
    const page = await probe.newPage();
    await page.goto(DJANGO_URL + "/assistant/saved/");
    await login(page, DJANGO_URL);
    found = await discover(page);
  } finally {
    await probe.close();
  }
  test.skip(found === null || found.chartTabId === null, "the viewer has no tab with a chart: nothing to compare");
  const id = (found as Found).chartTabId as number;
  for (const viewport of FIGURE_VIEWPORTS) {
    const django = await figureOn(browser, DJANGO_URL, viewport.width, viewport.height, tabPath(id, "view=chart", true));
    const web = await figureOn(browser, WEB_URL, viewport.width, viewport.height, tabPath(id, "view=chart", false));
    expect(django.width, `figure width at ${viewport.width} px (django ${django.width}, web ${web.width})`).toBeGreaterThan(0);
    expect(Math.abs(web.width - django.width), `figure width at ${viewport.width} px`).toBeLessThanOrEqual(2);
    expect(Math.abs(web.height - django.height), `figure height at ${viewport.width} px`).toBeLessThanOrEqual(2);
    expect(web.numbers, `numbers under the figure at ${viewport.width} px`).toEqual(django.numbers);
  }
});

// The chat dock: the grip and the «Яриа» history toggle. Each check starts from a tab that has chat lines (the toggle is
// drawn only then). The dock is compared by its own box (#ws-chat-pane), in its CSS place and after the moves.
const toggleHistory: Step = async (page) => {
  const toggle = page.locator(HISTORY_TOGGLE).first();
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
};

// One step is a key press on the grip: ArrowUp three times, then wait until the dock has settled (no data-settling).
const moveGripUp: Step = async (page) => {
  const grip = page.locator("[data-ws-dock-grip]").first();
  await grip.focus();
  for (let i = 0; i < 3; i++) await page.keyboard.press("ArrowUp");
  await page.waitForFunction(() => !document.querySelector("[data-settling]"), undefined, { timeout: 5_000 });
};

const chatTab = (f: Found, django: boolean) => (f.chatTabId === null ? null : tabPath(f.chatTabId, "page=0", django));

parity("workspace: chat dock in its CSS place, collapsed", "/assistant/saved/", "/assistant/saved/", [visitFound("dock", chatTab)], {
  signIn: true,
  clip: "#ws-chat-pane",
});

parity(
  "workspace: chat dock expanded",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitFound("dock", chatTab), toggleHistory],
  { signIn: true, clip: "#ws-chat-pane" },
);

parity(
  "workspace: chat dock after keyboard moves on the grip",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitFound("dock", chatTab), moveGripUp],
  { signIn: true, clip: "#ws-chat-pane" },
);

// The follow-up chips: the strip only. A chip press sends a question, so no check presses one. The chips list is
// skipped when the tab draws none.
const chipsStrip: Step = async (page) => {
  test.skip((await page.locator(CHIPS).count()) === 0, "the tab draws no follow-up chips");
  await expect(page.locator(CHIPS).first()).toBeVisible();
};

parity(
  "workspace: follow-up chips of an empty tab (starters)",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitFound("starters", (f, django) => (f.emptyTabId === null ? null : tabPath(f.emptyTabId, "page=0", django))), chipsStrip],
  { signIn: true, clip: CHIPS },
);

parity(
  "workspace: follow-up chips of a grouped tab",
  "/assistant/saved/",
  "/assistant/saved/",
  [visitFound("grouped chips", tabAddress((c) => new URLSearchParams({ group: c }))), chipsStrip],
  { signIn: true, clip: CHIPS },
);
