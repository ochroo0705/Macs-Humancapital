import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { MySavedPage } from "./MySavedPage";

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function fail(status: number, code: string, formErrors: string[] = []) {
  return {
    data: undefined,
    error: { form_errors: formErrors, field_errors: {}, code },
    response: { ok: false, status, headers: new Headers({ "content-type": "application/json" }) },
  };
}

// The API client is replaced by a stub that answers by path, so the real hooks run (as SavedListPage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

// The saved table's page and the report page are ported paths in these tests, so a row click goes through the router.
vi.mock("../../lib/ported", () => ({ isPorted: vi.fn(() => true) }));

const HOSTILE = "<img src=x onerror=alert(1)>";

const TABLE = {
  id: 3,
  kind: "table",
  name: "Жилийн тайлан",
  report_key: "",
  report_title: "",
  visibility: "shared",
  visibility_label: "Хамтын",
  updated: "2026-11-02T08:15:00Z",
  updated_on: "2026-11-02",
  open_url: "/assistant/saved/3/",
  can_delete: true,
};

const VIEW = {
  id: 7,
  kind: "view",
  name: "Ахлагч нарын харагдац",
  report_key: "staff",
  report_title: "Ажилтны жагсаалт",
  visibility: "private",
  visibility_label: "Хувийн",
  updated: "2026-11-20T10:00:00Z",
  updated_on: "2026-11-20",
  open_url: "/reports/staff/?emptype=senior",
  can_delete: true,
};

// The list answer, as the server echoes the cleaned search, kind and visibility.
function listAnswer(q: string, kind: string, visibility: string, rows: unknown[] = [TABLE, VIEW]) {
  return { data: { q, kind, visibility, rows }, error: undefined, response: { ok: true, status: 200 } };
}

// The query of each call to the list endpoint.
function listCalls() {
  return h.get.mock.calls.filter((call) => call[0] === "/api/v1/me/saved");
}

function queryOf(call: unknown[]): { q?: string; kind?: string; visibility?: string } {
  return (call[1] as { params?: { query?: object } } | undefined)?.params?.query ?? {};
}

// Shows the address's query string, so a test can read what the page wrote.
function Probe() {
  const { search } = useLocation();
  return <output data-testid="loc">{search}</output>;
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Probe />
        <Routes>
          <Route path="/me/saved/" element={<MySavedPage />} />
          <Route path="/assistant/saved/:pk/" element={<div>страница</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function location(): string {
  return screen.getByTestId("loc").textContent ?? "";
}

// The table row of a list entry, found by its name once the list has loaded.
async function rowOf(name: string): Promise<HTMLElement> {
  return (await screen.findByRole("link", { name })).closest("tr") as HTMLElement;
}

describe("MySavedPage", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.get.mockImplementation((path: string, init?: { params?: { query?: { q?: string; kind?: string; visibility?: string } } }) => {
      if (path === "/api/v1/me/saved") {
        const query = init?.params?.query ?? {};
        return Promise.resolve(listAnswer(query.q ?? "", query.kind ?? "", query.visibility ?? ""));
      }
      return Promise.resolve(listAnswer("", "", ""));
    });
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("renders a table row and a view row with their type labels", async () => {
    renderAt("/me/saved/");
    expect(await screen.findByRole("heading", { name: "Миний хадгалсан" })).toBeTruthy();
    expect(screen.getByText("Таны хадгалсан хүснэгт, тайлангийн харагдац.")).toBeTruthy();
    expect(within(await rowOf("Жилийн тайлан")).getByText("Хүснэгт")).toBeTruthy();
    expect(within(await rowOf("Ахлагч нарын харагдац")).getByText("Харагдац")).toBeTruthy();
  });

  it("a view row links to its open_url and shows the report title", async () => {
    renderAt("/me/saved/");
    const link = await screen.findByRole("link", { name: "Ахлагч нарын харагдац" });
    expect(link.getAttribute("href")).toBe("/reports/staff/?emptype=senior");
    expect(within(await rowOf("Ахлагч нарын харагдац")).getByText("Ажилтны жагсаалт")).toBeTruthy();
  });

  it("the tab «Харагдац» sets ?kind=view and the request carries it", async () => {
    renderAt("/me/saved/");
    await screen.findByRole("link", { name: "Жилийн тайлан" });
    const tab = screen.getByRole("tab", { name: "Харагдац" });
    fireEvent.click(tab);
    expect(location()).toBe("?kind=view");
    expect(tab.getAttribute("aria-selected")).toBe("true");
    expect(screen.getByRole("tab", { name: "Бүгд" }).getAttribute("aria-selected")).toBe("false");
    await waitFor(() => expect(listCalls().some((call) => queryOf(call).kind === "view")).toBe(true));
  });

  it("search is debounced and sent as q", async () => {
    vi.useFakeTimers();
    renderAt("/me/saved/");
    const box = screen.getByRole("searchbox", { name: "Хайх" });
    fireEvent.change(box, { target: { value: "тайлан" } });

    act(() => vi.advanceTimersByTime(249));
    expect(location()).toBe("");

    act(() => vi.advanceTimersByTime(1));
    expect(location()).toBe("?q=%D1%82%D0%B0%D0%B9%D0%BB%D0%B0%D0%BD");
    expect(listCalls().some((call) => queryOf(call).q === "тайлан")).toBe(true);
  });

  it("shows the load error line when the list fails", async () => {
    h.get.mockImplementation(() => Promise.resolve(fail(403, "forbidden")));
    renderAt("/me/saved/");
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText("Мэдээлэл ачаалж чадсангүй.")).toBeTruthy();
  });

  it("shows the plain empty text when nothing is saved, and «Олдсонгүй» when a filter matches nothing", async () => {
    h.get.mockImplementation(() => Promise.resolve(listAnswer("", "", "", [])));
    const plain = renderAt("/me/saved/");
    expect(await screen.findByText("Хадгалсан зүйл байхгүй")).toBeTruthy();
    expect(screen.queryByText("Олдсонгүй")).toBeNull();
    plain.unmount();

    h.get.mockImplementation(() => Promise.resolve(listAnswer("нет", "", "", [])));
    renderAt("/me/saved/?q=нет");
    expect(await screen.findByText("Олдсонгүй")).toBeTruthy();
    expect(screen.queryByText("Хадгалсан зүйл байхгүй")).toBeNull();
  });

  it("sets the page title and restores it on leave", async () => {
    const before = document.title;
    const { unmount } = renderAt("/me/saved/");
    await screen.findByRole("link", { name: "Жилийн тайлан" });
    expect(document.title).toBe("Миний хадгалсан · MACS Human Capital");
    unmount();
    expect(document.title).toBe(before);
  });
});

describe("MySavedPage delete", () => {
  // The list answers with the rows still in place until a delete has been sent; then without the deleted row.
  function listWithDeletable(rows: unknown[], postAnswer: (path: string, init: { params: { path: { pk: number } } }) => unknown) {
    const deleted = new Set<number>();
    h.get.mockImplementation(() =>
      Promise.resolve(listAnswer("", "", "", rows.filter((r) => !deleted.has((r as { id: number }).id)))),
    );
    h.post.mockImplementation((path: string, init: { params: { path: { pk: number } } }) => {
      const answer = postAnswer(path, init);
      if (answer && (answer as { response?: { ok?: boolean } }).response?.ok !== false) deleted.add(init.params.path.pk);
      return Promise.resolve(answer);
    });
  }

  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
  });
  afterEach(() => cleanup());

  it("delete asks first and then calls the table route for a table row", async () => {
    listWithDeletable([TABLE, VIEW], () => ok({ text: "Устгалаа." }));
    renderAt("/me/saved/");
    const row = await rowOf("Жилийн тайлан");

    fireEvent.click(within(row).getByText("Устгах", { selector: "summary" }));
    expect(screen.getByText("«Жилийн тайлан» устгах уу?")).toBeTruthy();
    expect(h.post).not.toHaveBeenCalled();

    fireEvent.click(within(row).getByRole("button", { name: "Устгах" }));
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/assistant/saved/{pk}/delete");
    expect(h.post.mock.calls[0][1].params.path.pk).toBe(3);
    await waitFor(() => expect(screen.queryByRole("link", { name: "Жилийн тайлан" })).toBeNull());
    expect(screen.getByText("Устгалаа.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ахлагч нарын харагдац" })).toBeTruthy();
  });

  it("delete asks first and then calls the view route for a view row", async () => {
    listWithDeletable([TABLE, VIEW], () => ok({ ok: true, redirect: "", error: "", form_errors: [], field_errors: {} }));
    renderAt("/me/saved/");
    const row = await rowOf("Ахлагч нарын харагдац");

    fireEvent.click(within(row).getByText("Устгах", { selector: "summary" }));
    expect(screen.getByText("«Ахлагч нарын харагдац» устгах уу?")).toBeTruthy();
    expect(h.post).not.toHaveBeenCalled();

    fireEvent.click(within(row).getByRole("button", { name: "Устгах" }));
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/reports/views/{pk}/delete");
    expect(h.post.mock.calls[0][1].params.path.pk).toBe(7);
    await waitFor(() => expect(screen.queryByRole("link", { name: "Ахлагч нарын харагдац" })).toBeNull());
    expect(screen.getByRole("link", { name: "Жилийн тайлан" })).toBeTruthy();
  });

  it("shows the refusal's line when the view delete is refused", async () => {
    listWithDeletable([VIEW], () => fail(403, "forbidden", ["Энэ харагдацыг устгах эрх алга."]));
    renderAt("/me/saved/");
    const row = await rowOf("Ахлагч нарын харагдац");
    fireEvent.click(within(row).getByText("Устгах", { selector: "summary" }));
    fireEvent.click(within(row).getByRole("button", { name: "Устгах" }));
    expect(await screen.findByText("Энэ харагдацыг устгах эрх алга.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ахлагч нарын харагдац" })).toBeTruthy();
  });
});
