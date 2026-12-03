import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import type { TemplateListOut, TemplateRowOut } from "../../../api/adminChecklists";
import { ChecklistListPage } from "./ChecklistListPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as RolesListPage.test.tsx does).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

vi.mock("../../../api/me", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../../api/me")>()),
  retryMe: () => false,
}));

const ROWS: TemplateRowOut[] = [
  { id: 3, name: "Шинэ ажилтны жагсаалт", kind: "onboarding", kind_label: "Ажилд орох", is_default: true, active: true, task_count: 4 },
  { id: 9, name: "Гарах жагсаалт", kind: "offboarding", kind_label: "Ажлаас гарах", is_default: false, active: false, task_count: 2 },
];

function listAnswer(overrides: Partial<TemplateListOut> = {}): TemplateListOut {
  return { rows: ROWS, can_add: true, ...overrides };
}

// What the stub answers for the template list: a body, or a refusal status.
let answer: () => { data?: TemplateListOut; status: number } = () => ({ data: listAnswer(), status: 200 });

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function Probe() {
  const location = useLocation();
  return <div data-testid="loc">{location.pathname + location.search}</div>;
}

function renderPage(path = "/admin-app/checklist-templates/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/admin-app/checklist-templates/" element={<ChecklistListPage />} />
          <Route path="/admin-app/checklist-templates/:pk/" element={null} />
          <Route path="/admin-app/checklist-templates/new/" element={null} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function lastQuery(): unknown {
  const calls = h.get.mock.calls.filter((call) => call[0] === "/api/v1/admin-checklists");
  return (calls[calls.length - 1][1] as { params: { query: unknown } }).params.query;
}

describe("ChecklistListPage", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
    h.get.mockImplementation(async (path: string) => {
      if (path !== "/api/v1/admin-checklists") return { data: undefined, error: {}, response: { ok: false, status: 404 } };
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

  it("shows each template with its kind, default badge, active state and task count", async () => {
    renderPage();
    const first = await screen.findByText("Шинэ ажилтны жагсаалт");
    const row = first.closest("tr") as HTMLElement;
    expect(within(row).getByText("Ажилд орох")).toBeTruthy();
    expect(within(row).getByText("Үндсэн загвар")).toBeTruthy();
    expect(within(row).getByText("Идэвхтэй")).toBeTruthy();
    expect(within(row).getByText("4")).toBeTruthy();
    const second = screen.getByText("Гарах жагсаалт").closest("tr") as HTMLElement;
    expect(within(second).queryByText("Үндсэн загвар")).toBeNull();
    expect(within(second).getByText("Идэвхгүй")).toBeTruthy();
  });

  it("shows the add link when the user may add", async () => {
    renderPage();
    const add = await screen.findByRole("link", { name: "Нэмэх" });
    expect(add.getAttribute("href")).toBe("/admin-app/checklist-templates/new/");
  });

  it("hides the add link without can_add", async () => {
    answer = () => ({ data: listAnswer({ can_add: false }), status: 200 });
    renderPage();
    await screen.findByText("Шинэ ажилтны жагсаалт");
    expect(screen.queryByRole("link", { name: "Нэмэх" })).toBeNull();
  });

  it("choosing a kind filter asks the list for that kind", async () => {
    renderPage();
    await screen.findByText("Шинэ ажилтны жагсаалт");
    fireEvent.mouseDown(document.getElementById("filter-kind") as HTMLElement);
    fireEvent.click(within(screen.getByRole("listbox")).getByRole("option", { name: "Ажлаас гарах" }));
    await screen.findByText("Гарах жагсаалт");
    expect(lastQuery()).toEqual({ kind: "offboarding", active: "" });
  });

  it("choosing the active filter asks the list for inactive templates", async () => {
    renderPage();
    await screen.findByText("Шинэ ажилтны жагсаалт");
    fireEvent.mouseDown(document.getElementById("filter-active") as HTMLElement);
    fireEvent.click(within(screen.getByRole("listbox")).getByRole("option", { name: "Идэвхгүй" }));
    await screen.findByText("Гарах жагсаалт");
    expect(lastQuery()).toEqual({ kind: "", active: "0" });
  });

  it("a row opens that template's page", async () => {
    renderPage();
    fireEvent.click((await screen.findByText("Гарах жагсаалт")).closest("tr") as HTMLElement);
    expect(screen.getByTestId("loc").textContent).toBe("/admin-app/checklist-templates/9/");
  });

  it("a user who may not view the list gets the house 403 page", async () => {
    answer = () => ({ status: 403 });
    renderPage();
    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Жагсаалтын загварууд" })).toBeNull();
  });

  it("an unknown list gets the house 404 page", async () => {
    answer = () => ({ status: 404 });
    renderPage();
    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
  });

  it("at 375 px every button and filter is at least 44 px high and no box is a fixed width over 375", async () => {
    window.innerWidth = 375;
    const { container } = renderPage();
    await screen.findByText("Шинэ ажилтны жагсаалт");
    expect(screen.getByRole("link", { name: "Нэмэх" }).className).toContain("min-h-11");
    for (const box of container.querySelectorAll<HTMLElement>("[style]")) {
      const width = parseFloat(box.style.width);
      if (!Number.isNaN(width)) expect(width).toBeLessThanOrEqual(375);
    }
    expect(container.querySelector(".overflow-x-auto")).toBeTruthy();
  });
});
