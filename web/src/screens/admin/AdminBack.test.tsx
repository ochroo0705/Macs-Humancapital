import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import { AdminBack } from "./AdminBack";

const h = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: vi.fn() },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

afterEach(() => cleanup());

function renderBack(to: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AdminBack to={to} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("AdminBack", () => {
  it("names the list as the sidebar does", async () => {
    h.get.mockResolvedValue({
      data: {
        groups: [
          { label: "G", tiles: [{ label: "Эрхийн бүлгүүд", count: 1, external: false, url: "/admin-app/roles/" }] },
        ],
        recent: [],
      },
      error: undefined,
      response: { ok: true, status: 200 },
    });
    renderBack("/admin-app/roles/");
    expect(await screen.findByRole("link", { name: "← Эрхийн бүлгүүд" })).toBeTruthy();
  });

  it("says «Жагсаалт» until the name is known", () => {
    h.get.mockImplementation(() => new Promise(() => {}));
    renderBack("/admin-app/roles/");
    expect(screen.getByRole("link", { name: "← Жагсаалт" }).getAttribute("href")).toBe("/admin-app/roles/");
  });
});
