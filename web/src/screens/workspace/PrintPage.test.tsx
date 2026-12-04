import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { StrictMode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router";
import type { WorkspacePrintOut } from "../../api/assistantWorkspace";
import { PrintPage } from "./PrintPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as in ReportPrintPage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: vi.fn() },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

const PRINT_OUT: WorkspacePrintOut = {
  title: "Тест хүснэгт",
  today: "2026-12-01",
  lines: ["Төлөв: идэвхтэй", "Эрэмбэ: Нэр (өсөх)"],
  headers: ["Нэр", "Цалин"],
  rows: [
    [
      { text: "Бат", numeric: false, after_number: false, label: "" },
      { text: "2,500,000", numeric: true, after_number: false, label: "" },
    ],
    [
      { text: "Дорж", numeric: false, after_number: false, label: "" },
      { text: "1,000,000", numeric: true, after_number: false, label: "" },
    ],
  ],
  cut: false,
  count: 2,
};

const EMPTY_OUT: WorkspacePrintOut = { ...PRINT_OUT, rows: [], count: 0 };

const REFUSAL_LINE = "Экспорт хийх боломжгүй.";

// A settled API answer, as the openapi-fetch client returns it.
function answer(body: unknown, status = 200) {
  return Promise.resolve({
    data: status === 200 ? body : undefined,
    error: status === 200 ? undefined : body,
    response: new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }),
  });
}

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

function renderPage(kind: "ws" | "saved" = "ws", url?: string, client = newClient(), strict = false) {
  const path = kind === "ws" ? "/assistant/workspace/:pk/print/" : "/assistant/saved/:pk/print/";
  const tree = (
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url ?? (kind === "ws" ? "/assistant/workspace/7/print/?page=0" : "/assistant/saved/7/print/")]}>
        <Routes>
          <Route path={path} element={<PrintPage kind={kind} />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  );
  return render(strict ? <StrictMode>{tree}</StrictMode> : tree);
}

describe("PrintPage", () => {
  const originalTitle = document.title;

  beforeEach(() => {
    h.get.mockReset();
    h.get.mockImplementation(() => answer(PRINT_OUT));
    // jsdom has no print dialog: every test stubs it, and the once-test counts the calls.
    vi.spyOn(window, "print").mockImplementation(() => undefined);
  });

  afterEach(() => {
    cleanup();
    document.title = originalTitle;
    vi.restoreAllMocks();
  });

  it("test_draws_title_date_lines_headers_rows_and_total", async () => {
    const { container } = renderPage();

    expect(await screen.findByRole("heading", { level: 1, name: "Тест хүснэгт" })).toBeTruthy();
    expect(screen.getByText("2026-12-01")).toBeTruthy();
    const filters = container.querySelector(".filters");
    expect(filters?.textContent).toBe("Төлөв: идэвхтэйЭрэмбэ: Нэр (өсөх)");
    const table = container.querySelector("table") as HTMLElement;
    expect(within(table).getAllByRole("columnheader").map((th) => th.textContent)).toEqual(["Нэр", "Цалин"]);
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(screen.getByText("Бат")).toBeTruthy();
    expect(screen.getByText("Дорж")).toBeTruthy();
    expect(screen.getByText("Нийт: 2").className).toBe("total");
  });

  it("test_cut_note_only_when_cut", async () => {
    const first = renderPage();
    await screen.findByText("Нийт: 2");
    expect(screen.queryByText(/^Эхний /)).toBeNull();
    first.unmount();

    h.get.mockImplementation(() => answer({ ...PRINT_OUT, cut: true, count: 500 }));
    renderPage();
    const note = await screen.findByText("Эхний 500 мөр.");
    expect(note.className).toBe("note");
  });

  it("test_empty_rows_show_the_no_rows_row_across_all_columns", async () => {
    h.get.mockImplementation(() => answer(EMPTY_OUT));
    const { container } = renderPage();

    const cell = await screen.findByText("Олдсонгүй");
    expect(cell.tagName).toBe("TD");
    expect(cell.getAttribute("colspan")).toBe("2");
    expect(container.querySelectorAll("tbody tr")).toHaveLength(1);
    expect(screen.getByText("Нийт: 0")).toBeTruthy();
  });

  it("test_number_cells_are_right_aligned", async () => {
    renderPage();

    const money = await screen.findByText("2,500,000");
    expect(money.className).toBe("text-right");
    expect(screen.getByText("Бат").className).toBe("");
  });

  it("test_calls_window_print_once_after_the_data_arrives", async () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => undefined);
    renderPage("ws", undefined, newClient(), true);

    await screen.findByText("Нийт: 2");
    await waitFor(() => expect(print).toHaveBeenCalled());
    expect(print).toHaveBeenCalledTimes(1);
  });

  it("test_refused_shows_the_409_line_and_does_not_print", async () => {
    h.get.mockImplementation(() => answer({ code: "refused", detail: REFUSAL_LINE }, 409));
    const print = vi.spyOn(window, "print").mockImplementation(() => undefined);
    const { container } = renderPage();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(REFUSAL_LINE);
    expect(container.querySelector("table")).toBeNull();
    expect(print).not.toHaveBeenCalled();
  });

  it("test_hostile_text_is_text", async () => {
    const hostile = '<img src="x" onerror="window.__hit=1">';
    h.get.mockImplementation(() =>
      answer({
        ...PRINT_OUT,
        title: `<script>window.__hit=1</script>${hostile}`,
        lines: [hostile],
        headers: [hostile],
        rows: [[{ text: hostile, numeric: false, after_number: false, label: "" }, { text: "ok", numeric: false, after_number: false, label: "" }]],
      }),
    );
    const { container } = renderPage();

    expect(await screen.findByText(`<script>window.__hit=1</script>${hostile}`, { selector: "h1" })).toBeTruthy();
    expect(screen.getByText(hostile, { selector: "td" })).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
    expect((window as unknown as { __hit?: number }).__hit).toBeUndefined();
  });

  it("test_non_numeric_pk_shows_the_failure_line_and_requests_nothing", async () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => undefined);
    renderPage("ws", "/assistant/workspace/abc/print/");

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("Татаж чадсангүй. Дахин оролдоно уу.");
    expect(h.get).not.toHaveBeenCalled();
    expect(print).not.toHaveBeenCalled();
  });

  it("test_button_hide_in_print_css", async () => {
    const { container } = renderPage();

    const button = await screen.findByRole("button", { name: "Хэвлэх" });
    expect(button.closest(".noprint")).not.toBeNull();
    expect(container.querySelector(".noprint")).not.toBeNull();

    const css = readFileSync(resolve(process.cwd(), "src/screens/workspace/print.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    expect(css).toMatch(/@media print \{[\s\S]*\.ws-print \.noprint \{ display: none; \}/);
    // The @page size is written by the page: a global rule in print.css would change every print of the app.
    expect(container.querySelector("style")?.textContent).toBe("@page { size: A4 landscape; margin: 12mm; }");
  });
});
