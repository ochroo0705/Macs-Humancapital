import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router";
import { SavedPage } from "./SavedPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as WorkspacePage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: vi.fn() },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

const HOSTILE = "<img src=x onerror=alert(1)>";

const TABLE = {
  id: 7,
  name: HOSTILE,
  visibility: "shared",
  visibility_label: "Хамтын",
};

// A table pane with one row of columns, as the server returns it (only the fields the page reads matter here).
const PANE = {
  column_options: [{ name: "ID", label: "Дугаар" }],
  conditions: [],
  controls: true,
  cut: false,
  empty_note: "",
  filters: [],
  first: 0,
  group_label: "",
  has_chart: false,
  has_next: false,
  has_prev: false,
  headers: [],
  last: 0,
  page: 0,
  paging: false,
  rows: [],
  sections: [],
  spec: { columns: [], filters: [], sort: [], group: "" },
  status_line: "",
  total: 0,
  unit: "мөр",
  unusable: 0,
};

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function fail(status: number, code?: string) {
  return {
    data: undefined,
    error: { form_errors: [], field_errors: {}, code },
    response: { ok: false, status },
  };
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/assistant/saved/:pk/" element={<SavedPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("SavedPage", () => {
  beforeEach(() => {
    h.get.mockReset();
  });

  afterEach(() => cleanup());

  it("shows the back link, the name as text, the visibility line and the pane links", async () => {
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/saved/{pk}") return Promise.resolve(ok(TABLE));
      return Promise.resolve(ok(PANE));
    });
    const { container } = renderAt("/assistant/saved/7/");

    const back = await screen.findByRole("link", { name: "‹ Хадгалсан хүснэгт" });
    expect(back.getAttribute("href")).toBe("/assistant/saved/");
    const heading = await screen.findByText(HOSTILE);
    expect(heading.tagName).toBe("H1");
    expect(screen.getByText("Хадгалсан хүснэгт · Хамтын")).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });

  it("points the Excel button and the print link at the saved table's own addresses", async () => {
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/saved/{pk}") return Promise.resolve(ok(TABLE));
      return Promise.resolve(ok(PANE));
    });
    const { container } = renderAt("/assistant/saved/7/");

    await screen.findByText(HOSTILE);
    await waitFor(() => expect(container.querySelector('a[href^="/assistant/saved/7/print/"]')).not.toBeNull());
    expect(screen.getByRole("button", { name: "Excel" })).toBeTruthy();
  });

  it("reads the pane for the saved table with the address", async () => {
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/saved/{pk}") return Promise.resolve(ok(TABLE));
      return Promise.resolve(ok(PANE));
    });
    renderAt("/assistant/saved/7/?page=0");
    await screen.findByText(HOSTILE);
    const paneCall = h.get.mock.calls.find((call) => call[0] === "/api/v1/assistant/saved/{pk}/table");
    expect(paneCall).toBeTruthy();
    expect(paneCall?.[1]?.params?.path?.pk).toBe(7);
  });

  it("shows the not-found page when the table is not the viewer's", async () => {
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/saved/{pk}") return Promise.resolve(fail(404));
      return Promise.resolve(fail(404));
    });
    renderAt("/assistant/saved/7/");
    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
  });

  it("shows the not-found page when the workspace is off", async () => {
    h.get.mockImplementation(() => Promise.resolve(fail(404, "workspace_off")));
    renderAt("/assistant/saved/7/");
    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
  });
});

describe("SavedPage chart toggle", () => {
  beforeEach(() => {
    h.get.mockReset();
  });
  afterEach(() => cleanup());

  it("test_saved_page_has_no_toggle", async () => {
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/saved/{pk}") return Promise.resolve(ok(TABLE));
      if (path === "/api/v1/assistant/saved/{pk}/table") return Promise.resolve(ok({ ...PANE, has_chart: true }));
      return new Promise(() => {});
    });
    renderAt("/assistant/saved/7/?view=table");
    expect(await screen.findByRole("heading", { level: 1 })).toBeTruthy();
    await waitFor(() => expect(h.get.mock.calls.some(([path]) => path === "/api/v1/assistant/saved/{pk}/table")).toBe(true));
    expect(screen.queryByRole("group", { name: "Харагдац" })).toBeNull();
    expect(screen.queryByRole("link", { name: "График" })).toBeNull();
  });
});
