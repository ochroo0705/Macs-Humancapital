import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { SavedListPage } from "./SavedListPage";
import { isPorted } from "../../../lib/ported";

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function fail(status: number, code?: string) {
  return { data: undefined, error: { form_errors: [], field_errors: {}, code }, response: { ok: false, status } };
}

// The API client is replaced by a stub that answers by path, so the real hooks run (as ListsIndexPage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

// The saved table's page is a ported path in these tests, so a row click goes through the router.
vi.mock("../../../lib/ported", () => ({ isPorted: vi.fn(() => true) }));

const HOSTILE = "<img src=x onerror=alert(1)>";

const SHARED = {
  id: 3,
  name: "Жилийн тайлан",
  visibility: "shared",
  visibility_label: "Хамтын",
  author: "Бат Дорж",
  can_delete: true,
  updated: "2026-11-02T08:15:00Z",
  updated_on: "2026-11-02",
};

const PRIVATE = {
  id: 4,
  name: HOSTILE,
  visibility: "private",
  visibility_label: "Хувийн",
  author: "",
  can_delete: true,
  updated: "2026-10-30T10:00:00Z",
  updated_on: "2026-10-30",
};

// The list answer, as the server echoes the cleaned search and visibility.
function listAnswer(q: string, visibility: string, rows: unknown[] = [SHARED, PRIVATE]) {
  return { data: { q, visibility, rows }, error: undefined, response: { ok: true, status: 200 } };
}

// The path and query of each call to the list endpoint.
function listCalls() {
  return h.get.mock.calls.filter((call) => call[0] === "/api/v1/assistant/saved");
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
          <Route path="/assistant/saved/" element={<SavedListPage />} />
          <Route path="/assistant/saved/:pk/" element={<div>страница</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function location(): string {
  return screen.getByTestId("loc").textContent ?? "";
}

describe("SavedListPage", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.get.mockImplementation((path: string, init?: { params?: { query?: { q?: string; visibility?: string } } }) => {
      if (path === "/api/v1/assistant/saved") {
        return Promise.resolve(listAnswer(init?.params?.query?.q ?? "", init?.params?.query?.visibility ?? ""));
      }
      return Promise.resolve(listAnswer("", ""));
    });
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("shows the heading, the intro and the rows with their captions", async () => {
    renderAt("/assistant/saved/");
    expect(await screen.findByRole("heading", { name: "Хадгалсан хүснэгт" })).toBeTruthy();
    expect(
      screen.getByText("«Асуулт, хүснэгт» хэсгээс хадгалсан хүснэгтүүд. Хамтын хүснэгтийг бүх хэрэглэгч харна; хувийнхийг зөвхөн зохиогч нь харна."),
    ).toBeTruthy();
    const link = await screen.findByRole("link", { name: "Жилийн тайлан" });
    expect(link.getAttribute("href")).toBe("/assistant/saved/3/");
    expect(screen.getByText("2026-11-02")).toBeTruthy();
    expect(screen.getByText("Бат Дорж")).toBeTruthy();
  });

  it("shows the date the server gives (the site's time zone), not the browser's", async () => {
    h.get.mockImplementation(() =>
      Promise.resolve(listAnswer("", "", [{ ...SHARED, updated: "2026-11-29T18:30:00Z", updated_on: "2026-11-30" }])),
    );
    renderAt("/assistant/saved/");
    expect(await screen.findByText("2026-11-30")).toBeTruthy();
  });

  it("shows the not-found page when the workspace is off for the viewer", async () => {
    h.get.mockImplementation(() => Promise.resolve(fail(404, "workspace_off")));
    renderAt("/assistant/saved/");
    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
    expect(screen.queryByText("Мэдээлэл ачаалж чадсангүй.")).toBeNull();
  });

  it("treats an unknown visibility as «Бүгд» and does not send it", async () => {
    renderAt("/assistant/saved/?visibility=bogus");
    expect(await screen.findByRole("link", { name: "Жилийн тайлан" })).toBeTruthy();
    const select = screen.getByRole("combobox", { name: "Харагдах байдал" }) as HTMLSelectElement;
    expect(select.value).toBe("");
    expect(listCalls().some((call) => call[1]?.params?.query?.visibility === "bogus")).toBe(false);
  });

  it("sends the chosen visibility to the API", async () => {
    renderAt("/assistant/saved/");
    await screen.findByRole("link", { name: "Жилийн тайлан" });
    fireEvent.change(screen.getByRole("combobox", { name: "Харагдах байдал" }), { target: { value: "private" } });
    await waitFor(() =>
      expect(listCalls().some((call) => call[1]?.params?.query?.visibility === "private")).toBe(true),
    );
  });

  it("shows a dash for a table with no author", async () => {
    renderAt("/assistant/saved/");
    const row = (await screen.findByText(HOSTILE)).closest("tr");
    expect(row).toBeTruthy();
    expect(within(row as HTMLElement).getByText("—")).toBeTruthy();
  });

  it("keeps a hostile table name as text", async () => {
    const { container } = renderAt("/assistant/saved/");
    expect(await screen.findByText(HOSTILE)).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });

  it("sends the search after 250 ms and writes it to the address, replacing it", async () => {
    vi.useFakeTimers();
    renderAt("/assistant/saved/");
    const box = screen.getByRole("searchbox", { name: "Хайх" });
    fireEvent.change(box, { target: { value: "тайлан" } });

    act(() => vi.advanceTimersByTime(249));
    expect(location()).toBe("");

    act(() => vi.advanceTimersByTime(1));
    expect(location()).toBe("?q=%D1%82%D0%B0%D0%B9%D0%BB%D0%B0%D0%BD");
    expect(listCalls().some((call) => call[1]?.params?.query?.q === "тайлан")).toBe(true);
  });

  it("writes the visibility to the address at once", async () => {
    renderAt("/assistant/saved/");
    const select = screen.getByRole("combobox", { name: "Харагдах байдал" });
    fireEvent.change(select, { target: { value: "shared" } });
    expect(location()).toBe("?visibility=shared");
    expect(await screen.findByRole("link", { name: "Жилийн тайлан" })).toBeTruthy();
  });

  it("opens the table's page when the whole row is clicked", async () => {
    renderAt("/assistant/saved/");
    const row = (await screen.findByRole("link", { name: "Жилийн тайлан" })).closest("tr") as HTMLElement;
    fireEvent.click(row);
    expect(await screen.findByText("страница")).toBeTruthy();
  });

  it("a row whose page is not a React page is logged and the page stays, with no full page load", async () => {
    const assign = vi.fn();
    const original = window.location;
    Object.defineProperty(window, "location", { value: { href: "", assign }, writable: true, configurable: true });
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    try {
      renderAt("/assistant/saved/");
      const row = (await screen.findByRole("link", { name: "Жилийн тайлан" })).closest("tr") as HTMLElement;
      vi.mocked(isPorted).mockReturnValueOnce(false);
      fireEvent.click(row);
      expect(error).toHaveBeenCalledWith(expect.any(String), expect.stringMatching(/^\/assistant\/saved\/\d+\/$/));
      expect(assign).not.toHaveBeenCalled();
      expect(window.location.href).toBe("");
      expect(screen.queryByText("страница")).toBeNull();
    } finally {
      error.mockRestore();
      Object.defineProperty(window, "location", { value: original, writable: true, configurable: true });
    }
  });

  it("shows the no-table text when nothing is saved", async () => {
    h.get.mockImplementation(() => Promise.resolve(listAnswer("", "", [])));
    renderAt("/assistant/saved/");
    expect(await screen.findByText("Хадгалсан хүснэгт бүртгэгдээгүй")).toBeTruthy();
    expect(screen.queryByText("Олдсонгүй")).toBeNull();
  });

  it("shows «Олдсонгүй» when a filter is on and nothing matches", async () => {
    h.get.mockImplementation(() => Promise.resolve(listAnswer("нет", "", [])));
    renderAt("/assistant/saved/?q=нет");
    expect(await screen.findByText("Олдсонгүй")).toBeTruthy();
    expect(screen.queryByText("Хадгалсан хүснэгт бүртгэгдээгүй")).toBeNull();
  });
});

describe("SavedListPage delete", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
  });
  afterEach(() => cleanup());

  // The list answers with the rows still in place, until a delete has been sent; then without the deleted row.
  function listWithDeletable(rows: unknown[]) {
    let deleted = false;
    h.get.mockImplementation(() =>
      Promise.resolve(listAnswer("", "", deleted ? rows.filter((r) => (r as { id: number }).id !== 3) : rows)),
    );
    h.post.mockImplementation(() => {
      deleted = true;
      return Promise.resolve(ok({ text: "Устгалаа." }));
    });
  }

  it("draws no delete control where the row says can_delete is false", async () => {
    h.get.mockImplementation(() => Promise.resolve(listAnswer("", "", [{ ...SHARED, can_delete: false }])));
    renderAt("/assistant/saved/");
    await screen.findByRole("link", { name: "Жилийн тайлан" });
    expect(screen.queryByText("Устгах")).toBeNull();
  });

  it("asks first with the table's name, then deletes and removes the row", async () => {
    listWithDeletable([SHARED]);
    renderAt("/assistant/saved/");
    await screen.findByRole("link", { name: "Жилийн тайлан" });

    fireEvent.click(screen.getByText("Устгах", { selector: "summary" }));
    expect(screen.getByText("«Жилийн тайлан» устгах уу?")).toBeTruthy();
    expect(h.post).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Устгах" }));
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/assistant/saved/{pk}/delete");
    expect(h.post.mock.calls[0][1].params.path.pk).toBe(3);
    await waitFor(() => expect(screen.queryByRole("link", { name: "Жилийн тайлан" })).toBeNull());
    expect(screen.getByText("Устгалаа.")).toBeTruthy();
  });

  it("the delete click does not open the row's page", async () => {
    listWithDeletable([SHARED]);
    renderAt("/assistant/saved/");
    await screen.findByRole("link", { name: "Жилийн тайлан" });
    fireEvent.click(screen.getByText("Устгах", { selector: "summary" }));
    expect(screen.queryByText("страница")).toBeNull();
    expect(screen.getByRole("link", { name: "Жилийн тайлан" })).toBeTruthy();
  });

  it("shows the refusal's text when the server says forbidden", async () => {
    listWithDeletable([SHARED]);
    h.post.mockResolvedValue({
      data: undefined,
      error: { form_errors: [], field_errors: {}, code: "forbidden", detail: "Энэ хүснэгтийг устгах эрх алга." },
      response: { ok: false, status: 403 },
    });
    renderAt("/assistant/saved/");
    await screen.findByRole("link", { name: "Жилийн тайлан" });
    fireEvent.click(screen.getByText("Устгах", { selector: "summary" }));
    fireEvent.click(screen.getByRole("button", { name: "Устгах" }));
    expect(await screen.findByText("Энэ хүснэгтийг устгах эрх алга.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Жилийн тайлан" })).toBeTruthy();
  });

  it("a click on the cell's empty area does not open the row's page", async () => {
    listWithDeletable([SHARED]);
    renderAt("/assistant/saved/");
    const cell = (await screen.findByText("Устгах", { selector: "summary" })).closest("td") as HTMLElement;
    fireEvent.click(cell);
    expect(screen.queryByText("страница")).toBeNull();
  });

  it("the delete summary opens the question", async () => {
    listWithDeletable([SHARED]);
    renderAt("/assistant/saved/");
    const summary = await screen.findByText("Устгах", { selector: "summary" });
    const details = summary.closest("details") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    fireEvent.click(summary);
    expect(details.open).toBe(true);
    expect(screen.getByText("«Жилийн тайлан» устгах уу?")).toBeTruthy();
  });

  it("after a delete, no request is made for the removed id", async () => {
    listWithDeletable([SHARED]);
    renderAt("/assistant/saved/");
    await screen.findByRole("link", { name: "Жилийн тайлан" });
    fireEvent.click(screen.getByText("Устгах", { selector: "summary" }));
    fireEvent.click(screen.getByRole("button", { name: "Устгах" }));
    await waitFor(() => expect(screen.queryByRole("link", { name: "Жилийн тайлан" })).toBeNull());
    expect(h.post).toHaveBeenCalledTimes(1);
    expect(h.get.mock.calls.some((call) => String(call[0]).includes("/3"))).toBe(false);
  });

  it("keeps a hostile name in the question as text", async () => {
    listWithDeletable([PRIVATE]);
    const { container } = renderAt("/assistant/saved/");
    await screen.findByText(HOSTILE);
    fireEvent.click(screen.getByText("Устгах", { selector: "summary" }));
    expect(screen.getByText(`«${HOSTILE}» устгах уу?`)).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });
});
