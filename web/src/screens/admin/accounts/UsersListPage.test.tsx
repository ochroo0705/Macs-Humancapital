import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import type { UserListOut, UserRowOut } from "../../../api/adminAccounts";
import { UsersListPage } from "./UsersListPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as in RolesListPage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

// The hook retries a 500 with back-off (retryMe). The tests answer at once: no retry here.
vi.mock("../../../api/me", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../../api/me")>()),
  retryMe: () => false,
}));

const ROWS: UserRowOut[] = [
  {
    id: 3,
    username: "bat.erdene",
    name: "Батаа Эрдэнэ",
    is_active: true,
    last_login: "2026-11-30T09:05:00",
    roles: ["Админ", "HR"],
  },
  { id: 8, username: "sara", name: "Сара", is_active: false, last_login: "", roles: [] },
];

// The user list answer as the server gives it; a test changes only the fields it needs.
function listAnswer(overrides: Partial<UserListOut> = {}): UserListOut {
  return { rows: ROWS, page: 1, pages: 1, q: "", can_add: true, total: 2, ...overrides };
}

// What the stub answers for the user list: a body, or a refusal status. It gets the query the hook sent.
let answer: (query: { q: string; page: number }) => { data?: UserListOut; status: number } = () => ({
  data: listAnswer(),
  status: 200,
});

// A query the stub leaves unanswered (a new search or page that is still loading).
let pending: (query: { q: string; page: number }) => boolean = () => false;

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function listCalls() {
  return h.get.mock.calls.filter((call) => call[0] === "/api/v1/admin-users");
}

// Shows the router's address, so a test can read what the URL became.
function Probe() {
  const location = useLocation();
  return <div data-testid="loc">{location.pathname + location.search}</div>;
}

function renderPage(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/admin-app/users/" element={<UsersListPage />} />
          <Route path="/admin-app/users/:id/" element={null} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("UsersListPage", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
    h.get.mockImplementation(async (path: string, init: { params: { query: { q: string; page: number } } }) => {
      if (path !== "/api/v1/admin-users") return { data: undefined, error: {}, response: { ok: false, status: 404 } };
      if (pending(init.params.query)) return new Promise(() => {});
      const result = answer(init.params.query);
      if (result.data === undefined) return { data: undefined, error: {}, response: { ok: false, status: result.status } };
      return ok(result.data);
    });
  });

  afterEach(() => {
    cleanup();
    document.title = "";
    pending = () => false;
    answer = () => ({ data: listAnswer(), status: 200 });
  });

  it("draws the heading (no back link) and the five columns", async () => {
    renderPage("/admin-app/users/");

    expect(await screen.findByRole("heading", { name: "Хэрэглэгчид" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "← Админ хэсэг" })).toBeNull(); // the sidebar is the way back
    const table = (await screen.findByRole("table")) as HTMLTableElement;
    const headers = table.querySelectorAll("thead th");
    expect(Array.from(headers).map((th) => th.textContent)).toEqual([
      "Нэвтрэх нэр",
      "Нэр",
      "Эрх",
      "Идэвхтэй",
      "Сүүлд нэвтэрсэн",
    ]);
  });

  it("shows each cell in its column: username, name, role chips, active text and the last login", async () => {
    renderPage("/admin-app/users/");

    const row = (await screen.findByText("bat.erdene")).closest("tr") as HTMLElement;
    const cells = row.querySelectorAll("td");
    expect(cells[0].textContent).toBe("bat.erdene");
    expect(cells[1].textContent).toBe("Батаа Эрдэнэ");
    expect(cells[2].textContent).toBe("АдминHR");
    expect(cells[2].querySelectorAll("span")).toHaveLength(2);
    expect(cells[3].textContent).toBe("Тийм");
    expect(cells[4].textContent).toBe("2026-11-30 09:05");
    expect(cells[4].textContent).not.toMatch(/AM|PM|a\.m\.|p\.m\./);
  });

  it("shows the dash for an empty last login and Үгүй for an inactive user", async () => {
    renderPage("/admin-app/users/");

    const row = (await screen.findByText("sara")).closest("tr") as HTMLElement;
    const cells = row.querySelectorAll("td");
    expect(cells[2].textContent).toBe("");
    expect(cells[3].textContent).toBe("Үгүй");
    expect(cells[4].textContent).toBe("—");
  });

  it("greys the row of an inactive user and not the active one", async () => {
    renderPage("/admin-app/users/");

    const inactive = (await screen.findByText("sara")).closest("tr") as HTMLElement;
    const active = screen.getByText("bat.erdene").closest("tr") as HTMLElement;
    expect(inactive.className.includes("text-slate-400")).toBe(true);
    expect(active.className.includes("text-slate-400")).toBe(false);
  });

  it("asks the user list with the search and the page from the address", async () => {
    renderPage("/admin-app/users/?q=bat&page=2");

    await screen.findByRole("heading", { name: "Хэрэглэгчид" });
    expect(listCalls()[0][1]).toEqual({ params: { query: { q: "bat", page: 2 } } });
  });

  it("sends the typed search after the delay, with page 1, and the address follows", async () => {
    renderPage("/admin-app/users/?page=3");
    await screen.findByRole("heading", { name: "Хэрэглэгчид" });

    // Fake timers only for the delay: the address does not change before 250 ms, and does at 250 ms.
    vi.useFakeTimers();
    try {
      fireEvent.change(screen.getByLabelText("Хайх"), { target: { value: "bat" } });
      act(() => {
        vi.advanceTimersByTime(249);
      });
      expect(screen.getByTestId("loc").textContent).toBe("/admin-app/users/?page=3");
      act(() => {
        vi.advanceTimersByTime(1);
      });
      expect(screen.getByTestId("loc").textContent).toBe("/admin-app/users/?q=bat");
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10);
      });
      expect(
        listCalls().some((call) => call[1].params.query.q === "bat" && call[1].params.query.page === 1),
      ).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps the last rows on screen while a new search loads", async () => {
    pending = (query) => query.q === "bat";
    renderPage("/admin-app/users/");
    expect(await screen.findByText("sara")).toBeTruthy();

    const box = screen.getByLabelText("Хайх");
    fireEvent.change(box, { target: { value: "bat" } });
    fireEvent.submit(box.closest("form") as HTMLFormElement);

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/users/?q=bat"));
    await waitFor(() => expect(listCalls().some((call) => call[1].params.query.q === "bat")).toBe(true));
    expect(screen.getByText("bat.erdene")).toBeTruthy();
    expect(screen.getByText("sara")).toBeTruthy();
  });

  it("keeps the rows of the current page on screen while the next page loads", async () => {
    answer = (query) => ({ data: listAnswer({ page: query.page, pages: 3, total: 120 }), status: 200 });
    pending = (query) => query.page === 2;
    renderPage("/admin-app/users/");

    expect(await screen.findByText("1 / 3")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Дараах" }));

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/users/?page=2"));
    expect(screen.getByText("bat.erdene")).toBeTruthy();
    expect(screen.getByText("1 / 3")).toBeTruthy();
  });

  it("the previous button goes back one page", async () => {
    answer = (query) => ({ data: listAnswer({ page: query.page, pages: 3, total: 120 }), status: 200 });
    renderPage("/admin-app/users/?page=3");

    expect(await screen.findByText("3 / 3")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Өмнөх" }));

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/users/?page=2"));
    expect(await screen.findByText("2 / 3")).toBeTruthy();
  });

  it("shows the dash in the name cell for an empty full name", async () => {
    answer = () => ({
      data: listAnswer({
        rows: [{ id: 9, username: "no.name", name: "", is_active: true, last_login: "", roles: [] }],
      }),
      status: 200,
    });
    renderPage("/admin-app/users/");

    const row = (await screen.findByText("no.name")).closest("tr") as HTMLElement;
    expect(row.querySelectorAll("td")[1].textContent).toBe("—");
  });

  it("shows the pager and the next page sets ?page=2", async () => {
    answer = (query) => ({ data: listAnswer({ page: query.page, pages: 3, total: 120 }), status: 200 });
    renderPage("/admin-app/users/");

    expect(await screen.findByText("1 / 3")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Дараах" }));

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/users/?page=2"));
    expect(await screen.findByText("2 / 3")).toBeTruthy();
  });

  it("shows no pager when there is one page", async () => {
    renderPage("/admin-app/users/");

    await screen.findByRole("heading", { name: "Хэрэглэгчид" });
    expect(screen.queryByRole("button", { name: "Дараах" })).toBeNull();
  });

  it("shows the empty line when a search matches no user", async () => {
    answer = () => ({ data: listAnswer({ rows: [], total: 0, q: "zzz" }), status: 200 });
    renderPage("/admin-app/users/?q=zzz");

    expect(await screen.findByText("Бичлэг олдсонгүй.")).toBeTruthy();
  });

  it("shows the not-found page when the list answers 404", async () => {
    answer = () => ({ data: undefined, status: 404 });
    renderPage("/admin-app/users/");

    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Нэмэх" })).toBeNull();
  });

  it("shows the forbidden page for a user without the right", async () => {
    answer = () => ({ data: undefined, status: 403 });
    renderPage("/admin-app/users/");

    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Нэмэх" })).toBeNull();
  });

  it("shows the alert when the list fails to load", async () => {
    answer = () => ({ data: undefined, status: 500 });
    renderPage("/admin-app/users/");

    expect((await screen.findByRole("alert")).textContent).toBe("Мэдээлэл ачаалж чадсангүй.");
  });

  it("shows «Нэмэх» linking to the add page when the user may add", async () => {
    renderPage("/admin-app/users/");

    const link = await screen.findByRole("link", { name: "Нэмэх" });
    expect(link.getAttribute("href")).toBe("/admin-app/users/new/");
  });

  it("hides «Нэмэх» when the user may not add", async () => {
    answer = () => ({ data: listAnswer({ can_add: false }), status: 200 });
    renderPage("/admin-app/users/");

    await screen.findByRole("heading", { name: "Хэрэглэгчид" });
    expect(screen.queryByRole("link", { name: "Нэмэх" })).toBeNull();
  });

  it("opens the user page when a row is clicked", async () => {
    renderPage("/admin-app/users/");

    fireEvent.click(await screen.findByText("sara"));

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/users/8/"));
  });

  it("opens the user page when Enter is pressed on a focused row", async () => {
    renderPage("/admin-app/users/");

    const row = (await screen.findByText("bat.erdene")).closest("tr") as HTMLElement;
    expect(row.getAttribute("tabindex")).toBe("0");
    fireEvent.keyDown(row, { key: "Enter" });

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/users/3/"));
  });

  it("opens the user page when Space is pressed on a focused row", async () => {
    renderPage("/admin-app/users/");

    const row = (await screen.findByText("sara")).closest("tr") as HTMLElement;
    fireEvent.keyDown(row, { key: " " });

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/users/8/"));
  });

  it("puts the table in its own scrolling box", async () => {
    renderPage("/admin-app/users/");

    const table = (await screen.findByRole("table")) as HTMLTableElement;
    expect(table.parentElement?.className.includes("overflow-x-auto")).toBe(true);
  });
});
