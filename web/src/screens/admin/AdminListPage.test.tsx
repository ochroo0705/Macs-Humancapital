import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router";
import type { AdminListOut } from "../../api/adminPanel";
import { AdminListPage } from "./AdminListPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as in ListPage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

const COLUMNS = [
  { name: "name", label: "Нэр", kind: "text" as const },
  { name: "sent_on", label: "Огноо", kind: "date" as const },
];

const ROWS = [
  { id: 4, cells: ["Хүсэлт 4", "2026-11-30T09:05:00"] },
  { id: 9, cells: ["Хүсэлт 9", "2026-11-29"] },
];

// The list answer as the server gives it; a test changes only the fields it needs.
function listAnswer(overrides: Partial<AdminListOut> = {}): AdminListOut {
  return {
    slug: "demo-request",
    label: "Хүсэлт",
    columns: COLUMNS,
    rows: ROWS,
    page: 1,
    pages: 1,
    total: 2,
    q: "",
    searchable: true,
    can_add: true,
    can_change: true,
    ...overrides,
  };
}

// The list the stub answers with. It gets the query the hook sent, so a test can answer by page or search text.
let answer: (query: { q: string; page: number }) => { data?: AdminListOut; status: number } = () => ({
  data: listAnswer(),
  status: 200,
});

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function listCalls() {
  return h.get.mock.calls.filter((call) => call[0] === "/api/v1/admin-panel/{slug}");
}

// Shows the router's address, so a test can read what the URL became.
function Probe() {
  const location = useLocation();
  return <div data-testid="loc">{location.pathname + location.search}</div>;
}

// A button that moves the router to another model, as the palette or a link would.
function SlugSwitch() {
  const navigate = useNavigate();
  return (
    <button type="button" onClick={() => navigate("/admin-app/hold/")}>
      Сонгох тест
    </button>
  );
}

function renderPage(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/admin-app/:slug/" element={<AdminListPage />} />
          <Route path="/admin-app/:slug/:id/" element={null} />
        </Routes>
        <Probe />
        <SlugSwitch />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("AdminListPage", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
    h.get.mockImplementation(
      async (path: string, init: { params: { path: { slug: string }; query: { q: string; page: number } } }) => {
      if (path !== "/api/v1/admin-panel/{slug}") return { data: undefined, error: {}, response: { ok: false, status: 404 } };
      // The model "hold" answers only when a test lets it: until then its list is loading.
      if (init.params.path.slug === "hold") return new Promise(() => {});
      const result = answer(init.params.query);
      if (result.data === undefined) return { data: undefined, error: {}, response: { ok: false, status: result.status } };
      return ok(result.data);
    });
  });

  afterEach(() => {
    cleanup();
    document.title = "";
    answer = () => ({ data: listAnswer(), status: 200 });
  });

  it("draws the heading (no back link), the columns and the rows", async () => {
    renderPage("/admin-app/demo-request/");

    expect(await screen.findByRole("heading", { name: "Хүсэлт" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "← Админ хэсэг" })).toBeNull(); // the sidebar is the way back
    expect(screen.getByRole("columnheader", { name: "Нэр" })).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Огноо" })).toBeTruthy();
    expect(screen.getByText("Хүсэлт 4")).toBeTruthy();
    expect(screen.getByText("Хүсэлт 9")).toBeTruthy();
  });

  it("formats a date cell", async () => {
    renderPage("/admin-app/demo-request/");

    expect(await screen.findByText("2026-11-30")).toBeTruthy();
  });

  it("sets the page title from the label", async () => {
    renderPage("/admin-app/demo-request/");

    await waitFor(() => expect(document.title).toBe("Хүсэлт · MACS Human Capital"));
  });

  it("asks the list of the slug in the route with the search and the page", async () => {
    renderPage("/admin-app/demo-request/?q=ban&page=2");

    await screen.findByRole("heading", { name: "Хүсэлт" });
    expect(listCalls()[0][1]).toEqual({ params: { path: { slug: "demo-request" }, query: { q: "ban", page: 2 } } });
  });

  it("makes the whole row a tab stop with a hover highlight when the user may change", async () => {
    renderPage("/admin-app/demo-request/");

    const row = (await screen.findByText("Хүсэлт 4")).closest("tr") as HTMLElement;
    expect(row.getAttribute("tabindex")).toBe("0");
    expect(row.className.includes("hover:bg-violet-50")).toBe(true);
    expect(row.className.includes("select-none")).toBe(true);
  });

  it("opens the edit page of the row on a click when the user may change", async () => {
    renderPage("/admin-app/demo-request/");

    fireEvent.click(await screen.findByText("Хүсэлт 9"));

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/demo-request/9/"));
  });

  it("opens the edit page of the row on Enter when the user may change", async () => {
    renderPage("/admin-app/demo-request/");

    // Keys go to the focused row itself (tabIndex 0), not to a cell inside it.
    const row = (await screen.findByText("Хүсэлт 4")).closest("tr") as HTMLElement;
    fireEvent.keyDown(row, { key: "Enter" });

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/demo-request/4/"));
  });

  it("shows read-only rows without a tab stop, a click, or a hover highlight", async () => {
    answer = () => ({ data: listAnswer({ can_change: false }), status: 200 });
    renderPage("/admin-app/demo-request/");

    const row = (await screen.findByText("Хүсэлт 4")).closest("tr") as HTMLElement;
    expect(row.getAttribute("tabindex")).toBeNull();
    expect(row.className.includes("hover:bg-violet-50")).toBe(false);
    fireEvent.click(row);
    expect(screen.getByTestId("loc").textContent).toBe("/admin-app/demo-request/");
  });

  it("drops the old model's rows while a new model loads", async () => {
    renderPage("/admin-app/demo-request/");
    expect(await screen.findByText("Хүсэлт 4")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Сонгох тест" }));

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/hold/"));
    expect(screen.queryByText("Хүсэлт 4")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Хүсэлт" })).toBeNull();
  });

  it("shows the «Нэмэх» link to the add page when the user may add", async () => {
    renderPage("/admin-app/demo-request/");

    expect(await screen.findByRole("link", { name: "Нэмэх" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Нэмэх" }).getAttribute("href")).toBe("/admin-app/demo-request/new/");
  });

  it("hides «Нэмэх» when the user may not add", async () => {
    answer = () => ({ data: listAnswer({ can_add: false }), status: 200 });
    renderPage("/admin-app/demo-request/");

    await screen.findByRole("heading", { name: "Хүсэлт" });
    expect(screen.queryByRole("link", { name: "Нэмэх" })).toBeNull();
  });

  it("shows the search box only when the model searches", async () => {
    renderPage("/admin-app/demo-request/");
    await screen.findByRole("heading", { name: "Хүсэлт" });
    expect(screen.getByLabelText("Хайх")).toBeTruthy();
    cleanup();

    answer = () => ({ data: listAnswer({ searchable: false }), status: 200 });
    renderPage("/admin-app/demo-request/");
    await screen.findByRole("heading", { name: "Хүсэлт" });
    expect(screen.queryByLabelText("Хайх")).toBeNull();
  });

  it("sends the search text of the search box to the address without a page", async () => {
    renderPage("/admin-app/demo-request/?page=3");
    await screen.findByRole("heading", { name: "Хүсэлт" });

    const box = screen.getByLabelText("Хайх").closest("form") as HTMLFormElement;
    fireEvent.change(screen.getByLabelText("Хайх"), { target: { value: "ban" } });
    fireEvent.submit(box);

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/demo-request/?q=ban"));
  });

  it("shows the pager and the next page sets ?page=2", async () => {
    answer = (query) => ({ data: listAnswer({ page: query.page, pages: 3, total: 120 }), status: 200 });
    renderPage("/admin-app/demo-request/");

    expect(await screen.findByText("1 / 3")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Дараах" }));

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/demo-request/?page=2"));
    expect(await screen.findByText("2 / 3")).toBeTruthy();
  });

  it("disables the previous button on the first page", async () => {
    answer = (query) => ({ data: listAnswer({ page: query.page, pages: 3 }), status: 200 });
    renderPage("/admin-app/demo-request/");

    await screen.findByText("1 / 3");
    expect((screen.getByRole("button", { name: "Өмнөх" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("shows no pager when there is one page", async () => {
    renderPage("/admin-app/demo-request/");

    await screen.findByRole("heading", { name: "Хүсэлт" });
    expect(screen.queryByRole("button", { name: "Дараах" })).toBeNull();
  });

  it("shows the empty line when no row matches", async () => {
    answer = () => ({ data: listAnswer({ rows: [], total: 0 }), status: 200 });
    renderPage("/admin-app/demo-request/?q=zzz");

    expect(await screen.findByText("Бичлэг олдсонгүй.")).toBeTruthy();
  });

  it("puts the table in its own scrolling box", async () => {
    renderPage("/admin-app/demo-request/");

    const table = (await screen.findByRole("table")) as HTMLTableElement;
    expect(table.parentElement?.className.includes("overflow-x-auto")).toBe(true);
  });

  it("shows the forbidden screen for a user without the right", async () => {
    answer = () => ({ data: undefined, status: 403 });
    renderPage("/admin-app/demo-request/");

    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Нэмэх" })).toBeNull();
  });

  it("shows the not-found screen for an unknown model", async () => {
    answer = () => ({ data: undefined, status: 404 });
    renderPage("/admin-app/nope/");

    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Нэмэх" })).toBeNull();
  });
});
