import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Link, MemoryRouter, Route, Routes } from "react-router";
import type { AdminHomeOut } from "../../api/adminPanel";
import { AdminLayout } from "./AdminLayout";

const h = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: vi.fn() },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

const HOME: AdminHomeOut = {
  groups: [
    {
      label: "Хэрэглэгч ба эрх",
      tiles: [{ label: "Хэрэглэгчид", count: 42, external: false, url: "/admin-app/users/" }],
    },
  ],
  recent: [],
};

let reply: { data?: AdminHomeOut; status: number } = { data: HOME, status: 200 };

beforeEach(() => {
  reply = { data: HOME, status: 200 };
  h.get.mockReset();
  h.get.mockImplementation(async () =>
    reply.data === undefined
      ? { data: undefined, error: { code: "forbidden" }, response: { ok: false, status: reply.status } }
      : { data: reply.data, error: undefined, response: { ok: true, status: 200 } },
  );
});

afterEach(() => cleanup());

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route element={<AdminLayout />}>
            <Route path="/admin-app/" element={<p>Нүүр хуудас</p>} />
            <Route
              path="/admin-app/users/"
              element={
                <>
                  <p>Хэрэглэгчдийн хуудас</p>
                  <Link to="/admin-app/">назад</Link>
                </>
              }
            />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("AdminLayout", () => {
  it("draws the page beside the sidebar", async () => {
    renderAt("/admin-app/users/");
    expect(screen.getByText("Хэрэглэгчдийн хуудас")).toBeTruthy();
    const navs = await screen.findAllByRole("navigation", { name: "Админ хэсгийн цэс" });
    expect(navs.length).toBe(1); // the phone block is closed
    expect(document.getElementById("admin-nav")).toBeTruthy();
  });

  it("opens the phone menu with the button and closes it when another page is picked", async () => {
    renderAt("/admin-app/users/");
    const button = await screen.findByRole("button", { name: /цэс/i });
    expect(button.textContent).toContain("Админ цэс · Хэрэглэгчид");
    expect(button.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(document.getElementById("admin-nav-phone")).toBeTruthy();
    expect((await screen.findAllByRole("navigation", { name: "Админ хэсгийн цэс" })).length).toBe(2);

    fireEvent.keyDown(button, { key: "Escape" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(button);
    fireEvent.click(screen.getByRole("link", { name: "назад" }));
    expect(screen.getByRole("button", { name: /цэс/i }).getAttribute("aria-expanded")).toBe("false");
    expect(document.getElementById("admin-nav-phone")).toBeNull();
  });

  it("shows the forbidden screen for a viewer without admin rights", async () => {
    reply = { status: 403 };
    renderAt("/admin-app/users/");
    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
    expect(screen.queryByText("Хэрэглэгчдийн хуудас")).toBeNull();
  });

  it("still shows the page while the menu is loading", () => {
    h.get.mockImplementation(() => new Promise(() => {}));
    renderAt("/admin-app/users/");
    expect(screen.getByText("Хэрэглэгчдийн хуудас")).toBeTruthy();
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.getByRole("status", { name: "Цэс ачаалж байна" })).toBeTruthy();
  });

  it("shows a short error with a retry when the menu cannot be loaded", async () => {
    reply = { status: 500 };
    renderAt("/admin-app/users/");
    expect(await screen.findByText("Цэсийг ачаалж чадсангүй.", {}, { timeout: 15000 })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Дахин оролдох" })).toBeTruthy();
    expect(screen.getByText("Хэрэглэгчдийн хуудас")).toBeTruthy();
  }, 20000);
});
