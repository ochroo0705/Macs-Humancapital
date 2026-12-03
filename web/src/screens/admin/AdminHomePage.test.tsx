import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import type { AdminHomeOut } from "../../api/adminPanel";
import { AdminHomePage } from "./AdminHomePage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as in ListsIndexPage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: vi.fn() },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

// The home answer: two groups, one covered tile, one external tile without a count, and recent actions on two days.
function homeAnswer(overrides: Partial<AdminHomeOut> = {}): AdminHomeOut {
  return {
    groups: [
      {
        label: "Тохиргоо",
        tiles: [
          { label: "Хүсэлт", count: 7, external: false, url: "/admin-app/demo-request/" },
          { label: "Банк", count: null, external: true, url: "/admin/payroll/bank/" },
        ],
      },
      {
        label: "Хандалт",
        tiles: [{ label: "Хэрэглэгч", count: 3, external: true, url: "/admin/accounts/user/" }],
      },
    ],
    recent: [
      {
        day: "2026-11-30",
        items: [
          {
            action: "change",
            text: "Хүсэлт №4 засагдсан",
            time: "2026-11-30T09:05:00",
            url: "/admin-app/demo-request/4/",
          },
          { action: "add", text: "Тохиргоо нэмэгдсэн", time: "2026-11-30T08:00:00", url: null },
        ],
      },
      {
        day: "2026-11-29",
        items: [{ action: "delete", text: "Бичлэг устгагдсан", time: "2026-11-29T17:45:00", url: null }],
      },
    ],
    ...overrides,
  };
}

let answer: () => { data?: AdminHomeOut; error?: unknown; status: number } = () => ({
  data: homeAnswer(),
  status: 200,
});

beforeEach(() => {
  h.get.mockReset();
  h.get.mockImplementation(async (path: string) => {
    if (path === "/api/v1/admin-panel") {
      const a = answer();
      if (a.data === undefined) {
        return { data: undefined, error: a.error ?? {}, response: { ok: false, status: a.status } };
      }
      return { data: a.data, error: undefined, response: { ok: true, status: 200 } };
    }
    return { data: undefined, error: {}, response: { ok: false, status: 404 } };
  });
  answer = () => ({ data: homeAnswer(), status: 200 });
  document.title = "start";
});

afterEach(() => {
  cleanup();
});

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/admin-app/"]}>
        <AdminHomePage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("AdminHomePage", () => {
  it("renders the title and the page title", async () => {
    renderPage();

    expect(screen.getByRole("heading", { level: 1, name: "Админ хэсэг" })).toBeTruthy();
    expect(document.title).toBe("Админ хэсэг · MACS Human Capital");
    await screen.findByText("Тохиргоо");
  });

  it("shows each group as a labelled section with its tiles and counts", async () => {
    renderPage();

    const section = (await screen.findByRole("heading", { level: 2, name: "Тохиргоо" })).closest("section");
    expect(section).toBeTruthy();
    expect(within(section as HTMLElement).getByText("Хүсэлт")).toBeTruthy();
    expect(within(section as HTMLElement).getByText("7")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: "Хандалт" })).toBeTruthy();
    expect(screen.getByText("3")).toBeTruthy();
  });

  it("a tile with no count shows only its label", async () => {
    renderPage();

    const bank = await screen.findByRole("link", { name: /Банк/ });
    expect(bank.textContent).not.toMatch(/\d/);
  });

  it("an external tile is a plain link to Django admin with the Django tag", async () => {
    renderPage();

    const link = await screen.findByRole("link", { name: /Хэрэглэгч/ });
    expect(link.tagName).toBe("A");
    expect(link.getAttribute("href")).toBe("/admin/accounts/user/");
    expect(link.textContent).toContain("Django");
  });

  it("a covered tile links to its ported page and has no Django tag", async () => {
    renderPage();

    const link = await screen.findByRole("link", { name: /^Хүсэлт\s*7$/ });
    expect(link.getAttribute("href")).toBe("/admin-app/demo-request/");
    expect(link.textContent).not.toContain("Django");
  });

  it("recent actions are grouped under their day headings with Mongolian day text", async () => {
    renderPage();

    expect(await screen.findByRole("heading", { level: 2, name: "Сүүлийн үйлдлүүд" })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 3, name: "2026 оны 11-р сарын 30" })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 3, name: "2026 оны 11-р сарын 29" })).toBeTruthy();
    expect(screen.getByText(/2026-11-30 09:05/)).toBeTruthy();
    expect(screen.getByText("Хүсэлт №4 засагдсан")).toBeTruthy();
    expect(screen.getByText("Бичлэг устгагдсан")).toBeTruthy();
  });

  it("a recent row with a url is a link, one without is plain text", async () => {
    renderPage();

    const linked = await screen.findByRole("link", { name: /Хүсэлт №4 засагдсан/ });
    expect(linked.getAttribute("href")).toBe("/admin-app/demo-request/4/");
    expect(screen.queryByRole("link", { name: /Тохиргоо нэмэгдсэн/ })).toBeNull();
    expect(screen.getByText("Тохиргоо нэмэгдсэн")).toBeTruthy();
  });

  it("no English month names appear on the page", async () => {
    renderPage();

    await screen.findByText("Хүсэлт №4 засагдсан");
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/\b(January|February|March|April|May|June|July|August|September|October|November|December)\b/);
  });

  it("shows the loading line while the home loads", () => {
    h.get.mockImplementation(() => new Promise(() => {}));
    renderPage();

    expect(screen.getByText("Ачаалж байна…")).toBeTruthy();
  });

  it("shows the error alert when the home fails", async () => {
    // 404 is not repeated by the retry rule (a 500 would be retried with back-off and outlast the test timeout).
    answer = () => ({ error: {}, status: 404 });
    renderPage();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("Мэдээлэл ачаалж чадсангүй.");
  });

  it("shows the forbidden screen for a user without admin rights", async () => {
    answer = () => ({ error: { code: "forbidden" }, status: 403 });
    renderPage();

    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
  });

  it("shows the empty line when there are no recent actions", async () => {
    answer = () => ({ data: homeAnswer({ recent: [] }), status: 200 });
    renderPage();

    expect(await screen.findByText("Үйлдэл алга.")).toBeTruthy();
    expect(screen.queryByRole("heading", { level: 3 })).toBeNull();
  });
});
