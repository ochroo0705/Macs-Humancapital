import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import type { RoleListOut, RoleRowOut } from "../../../api/adminAccounts";
import { RolesListPage } from "./RolesListPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as in AdminListPage.test.tsx).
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

const ROWS: RoleRowOut[] = [
  { id: 1, name: "Admin", label: "Админ", builtin: true, permission_count: 40, user_count: 2 },
  { id: 7, name: "scheduler", label: "Цагийн хуваарь", builtin: false, permission_count: 5, user_count: 0 },
];

// The role list answer as the server gives it; a test changes only the fields it needs.
function listAnswer(overrides: Partial<RoleListOut> = {}): RoleListOut {
  return { rows: ROWS, can_add: true, ...overrides };
}

// What the stub answers for the role list: a body, or a refusal status.
let answer: () => { data?: RoleListOut; status: number } = () => ({ data: listAnswer(), status: 200 });

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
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
          <Route path="/admin-app/roles/" element={<RolesListPage />} />
          <Route path="/admin-app/roles/:id/" element={null} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("RolesListPage", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
    h.get.mockImplementation(async (path: string) => {
      if (path !== "/api/v1/admin-roles") return { data: undefined, error: {}, response: { ok: false, status: 404 } };
      const result = answer();
      if (result.data === undefined) return { data: undefined, error: {}, response: { ok: false, status: result.status } };
      return ok(result.data);
    });
  });

  afterEach(() => {
    cleanup();
    document.title = "";
    answer = () => ({ data: listAnswer(), status: 200 });
  });

  it("draws the heading (no back link), the columns and the rows with their counts", async () => {
    renderPage("/admin-app/roles/");

    expect(await screen.findByRole("heading", { name: "Эрхийн бүлгүүд" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "← Админ хэсэг" })).toBeNull(); // the sidebar is the way back
    expect(await screen.findByRole("columnheader", { name: "Нэр" })).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Эрх" })).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Хэрэглэгч" })).toBeTruthy();

    // The counts are checked by column index, so swapped columns fail.
    const builtin = (await screen.findByText("Админ")).closest("tr") as HTMLElement;
    const builtinCells = builtin.querySelectorAll("td");
    expect(builtinCells[0].textContent).toContain("Admin");
    expect(builtinCells[1].textContent).toBe("40");
    expect(builtinCells[2].textContent).toBe("2");

    const custom = screen.getByText("Цагийн хуваарь").closest("tr") as HTMLElement;
    const customCells = custom.querySelectorAll("td");
    expect(customCells[0].textContent).toContain("scheduler");
    expect(customCells[1].textContent).toBe("5");
    expect(customCells[2].textContent).toBe("0");
  });

  it("shows the «Үндсэн» tag only on a built-in role", async () => {
    renderPage("/admin-app/roles/");

    const builtin = (await screen.findByText("Админ")).closest("tr") as HTMLElement;
    const custom = screen.getByText("Цагийн хуваарь").closest("tr") as HTMLElement;
    expect(builtin.textContent).toContain("Үндсэн");
    expect(custom.textContent).not.toContain("Үндсэн");
    expect(screen.getAllByText("Үндсэн")).toHaveLength(1);
  });

  it("opens the role page when a row is clicked", async () => {
    renderPage("/admin-app/roles/");

    fireEvent.click(await screen.findByText("Цагийн хуваарь"));

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/roles/7/"));
  });

  it("opens the role page when Enter is pressed on a focused row", async () => {
    renderPage("/admin-app/roles/");

    const row = (await screen.findByText("Админ")).closest("tr") as HTMLElement;
    expect(row.getAttribute("tabindex")).toBe("0");
    fireEvent.keyDown(row, { key: "Enter" });

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/roles/1/"));
  });

  it("opens the role page when Space is pressed on a focused row", async () => {
    renderPage("/admin-app/roles/");

    const row = (await screen.findByText("Цагийн хуваарь")).closest("tr") as HTMLElement;
    fireEvent.keyDown(row, { key: " " });

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/roles/7/"));
  });

  it("shows the «Нэмэх» link to the add page when the user may add", async () => {
    renderPage("/admin-app/roles/");

    const link = await screen.findByRole("link", { name: "Нэмэх" });
    expect(link.getAttribute("href")).toBe("/admin-app/roles/new/");
  });

  it("hides «Нэмэх» when the user may not add", async () => {
    answer = () => ({ data: listAnswer({ can_add: false }), status: 200 });
    renderPage("/admin-app/roles/");

    await screen.findByRole("heading", { name: "Эрхийн бүлгүүд" });
    expect(screen.queryByRole("link", { name: "Нэмэх" })).toBeNull();
  });

  it("shows the empty line when there are no roles", async () => {
    answer = () => ({ data: listAnswer({ rows: [] }), status: 200 });
    renderPage("/admin-app/roles/");

    expect(await screen.findByText("Бичлэг олдсонгүй.")).toBeTruthy();
  });

  it("shows the alert when the list fails to load", async () => {
    answer = () => ({ data: undefined, status: 500 });
    renderPage("/admin-app/roles/");

    expect((await screen.findByRole("alert")).textContent).toBe("Мэдээлэл ачаалж чадсангүй.");
  });

  it("shows the forbidden screen for a user without the right", async () => {
    answer = () => ({ data: undefined, status: 403 });
    renderPage("/admin-app/roles/");

    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Нэмэх" })).toBeNull();
  });

  it("shows the not-found page when the list answers 404", async () => {
    answer = () => ({ data: undefined, status: 404 });
    renderPage("/admin-app/roles/");

    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Нэмэх" })).toBeNull();
  });

  it("puts the table in its own scrolling box", async () => {
    renderPage("/admin-app/roles/");

    const table = (await screen.findByRole("table")) as HTMLTableElement;
    expect(table.parentElement?.className.includes("overflow-x-auto")).toBe(true);
  });
});
