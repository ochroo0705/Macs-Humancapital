import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router";
import { AdminSlugList } from "../AdminSlugList";
import { EMPTY } from "../AdminListPage";

// The API client is a stub answering by path, so the real hooks run (as in ReviewListPage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

const PLAN_PATH = "/api/v1/admin-mcp/plan";
const REVIEW_PATH = "/api/v1/admin-review/{slug}";
const NOTICE_TITLE = "Таны багцад AI холболт ороогүй байна";
const NOTICE_BODY = "Энэ боломжийг нэмэх бол InfoSystems-тэй холбогдоно уу.";
const ADD_MCP = "Токен үүсгэх";

function answer(status: number, data: unknown) {
  return {
    data: status < 300 ? data : undefined,
    error: status < 300 ? undefined : data,
    response: new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json" } }),
  };
}

// A review list answer: the rows the test sets (one token by default), one action (revoke), a status filter, and the
// add flag the test sets.
function listFor(slug: string, canAdd: boolean) {
  return {
    slug,
    label: slug === "mcp-tokens" ? "AI холболтын токен" : "Шалгах дараалал",
    columns: [{ name: "name", label: "Нэр", kind: "text" }],
    filters: [{ name: "status", label: "Төлөв", choices: [{ value: "active", label: "Идэвхтэй" }] }],
    rows: tokenRows,
    page: 1,
    pages: 1,
    total: tokenRows.length,
    q: "",
    filter_values: {},
    actions: [{ name: "revoke", label: "Цуцлах", confirm: "Сонгосон токенуудыг цуцлах уу?" }],
    can_add: canAdd,
  };
}

const ONE_TOKEN = [{ id: 1, cells: ["Claude Desktop"], flags: [] }];

let planAnswer: () => unknown;
let canAdd: boolean;
let tokenRows: { id: number; cells: string[]; flags: string[] }[];

beforeEach(() => {
  h.get.mockReset();
  h.post.mockReset();
  planAnswer = () => answer(200, { in_plan: true });
  canAdd = true;
  tokenRows = ONE_TOKEN;
  h.get.mockImplementation((path: string, init?: { params?: { path?: { slug?: string } } }) => {
    if (path === PLAN_PATH) return planAnswer();
    if (path === REVIEW_PATH) {
      const slug = init?.params?.path?.slug ?? "";
      return answer(200, listFor(slug, canAdd));
    }
    return answer(404, { field_errors: {}, form_errors: [] });
  });
});

afterEach(() => {
  cleanup();
});

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          {/* The real route: AdminSlugList picks the token list (McpTokensListPage) or a review list by the slug. */}
          <Route path="/admin-app/:slug/" element={<AdminSlugList />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("the token list (mcp-tokens) and the AI холболт plan", () => {
  it("in plan: no notice, the add link shows, and the list rows show", async () => {
    renderAt("/admin-app/mcp-tokens/");
    const add = await screen.findByRole("link", { name: ADD_MCP });
    expect(add.getAttribute("href")).toBe("/admin-app/mcp-tokens/new/");
    expect(screen.getByText("Claude Desktop")).toBeTruthy();
    expect(screen.queryByText(NOTICE_TITLE)).toBeNull();
  });

  it("not in plan: the notice shows above the list, the add action is hidden, the rows stay", async () => {
    planAnswer = () => answer(200, { in_plan: false });
    renderAt("/admin-app/mcp-tokens/");
    expect(await screen.findByRole("heading", { name: NOTICE_TITLE })).toBeTruthy();
    expect(screen.getByText(NOTICE_BODY)).toBeTruthy();
    expect(screen.queryByRole("link", { name: ADD_MCP })).toBeNull();
    expect(screen.getByText("Claude Desktop")).toBeTruthy();
    // The list has its own status line, so the notice is found by its heading.
    const notice = screen.getByRole("heading", { name: NOTICE_TITLE }).closest("section");
    expect(notice?.className).toContain("bg-sky-50");
  });

  it("when the plan read fails: the list shows as before, with the add link", async () => {
    planAnswer = () => answer(403, { field_errors: {}, form_errors: [] });
    renderAt("/admin-app/mcp-tokens/");
    expect(await screen.findByRole("link", { name: ADD_MCP })).toBeTruthy();
    expect(screen.queryByText(NOTICE_TITLE)).toBeNull();
  });

  it("a user who may not add sees no add link, in plan or not", async () => {
    canAdd = false;
    renderAt("/admin-app/mcp-tokens/");
    expect(await screen.findByText("Claude Desktop")).toBeTruthy();
    expect(screen.queryByRole("link", { name: ADD_MCP })).toBeNull();
  });
});

describe("the other review lists are not affected", () => {
  it("help-examples keeps its add link and never asks for the plan", async () => {
    renderAt("/admin-app/help-examples/");
    const add = await screen.findByRole("link", { name: "Нэмэх" });
    expect(add.getAttribute("href")).toBe("/admin-app/help-examples/new/");
    expect(screen.queryByText(NOTICE_TITLE)).toBeNull();
    expect(h.get.mock.calls.some((call) => call[0] === PLAN_PATH)).toBe(false);
  });

  it("a review list with no add link shows no add link and no plan notice", async () => {
    renderAt("/admin-app/verified-queries/");
    expect(await screen.findByText("Claude Desktop")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Нэмэх" })).toBeNull();
    expect(screen.queryByRole("link", { name: ADD_MCP })).toBeNull();
    expect(screen.queryByText(NOTICE_TITLE)).toBeNull();
  });
});

// The controls (search box, status filter, table) when the plan is off and the customer has no tokens at all.
describe("the controls when the plan is off and there are no tokens", () => {
  it("off + no tokens: the title and the notice only, no search box, no filter, no table, no empty line", async () => {
    planAnswer = () => answer(200, { in_plan: false });
    tokenRows = [];
    renderAt("/admin-app/mcp-tokens/");
    expect(await screen.findByRole("heading", { name: NOTICE_TITLE })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1, name: "AI холболтын токен" })).toBeTruthy();
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(screen.queryByLabelText("Төлөв")).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByText(EMPTY)).toBeNull();
  });

  it("off + tokens exist: the notice, the search box, the filter and the rows all stay", async () => {
    planAnswer = () => answer(200, { in_plan: false });
    renderAt("/admin-app/mcp-tokens/");
    expect(await screen.findByText("Claude Desktop")).toBeTruthy();
    expect(screen.getByRole("heading", { name: NOTICE_TITLE })).toBeTruthy();
    expect(screen.getByRole("searchbox")).toBeTruthy();
    expect(screen.getByLabelText("Төлөв")).toBeTruthy();
    expect(screen.getByRole("table")).toBeTruthy();
  });

  it("off + a search that matches nothing: the search box stays (the customer does have tokens to find)", async () => {
    planAnswer = () => answer(200, { in_plan: false });
    tokenRows = [];
    renderAt("/admin-app/mcp-tokens/?q=zzz");
    expect(await screen.findByRole("heading", { name: NOTICE_TITLE })).toBeTruthy();
    expect(screen.getByRole("searchbox")).toBeTruthy();
    expect(screen.getByText(EMPTY)).toBeTruthy();
  });

  it("in plan + no tokens: the search box, the filter and the empty table stay as before", async () => {
    tokenRows = [];
    renderAt("/admin-app/mcp-tokens/");
    expect(await screen.findByText(EMPTY)).toBeTruthy();
    expect(screen.getByRole("searchbox")).toBeTruthy();
    expect(screen.getByLabelText("Төлөв")).toBeTruthy();
    expect(screen.getByRole("table")).toBeTruthy();
    expect(screen.queryByText(NOTICE_TITLE)).toBeNull();
  });

  it("the other review lists keep their controls when empty, plan or not", async () => {
    tokenRows = [];
    renderAt("/admin-app/help-examples/");
    expect(await screen.findByText(EMPTY)).toBeTruthy();
    expect(screen.getByRole("searchbox")).toBeTruthy();
    expect(screen.getByLabelText("Төлөв")).toBeTruthy();
    expect(screen.getByRole("table")).toBeTruthy();
    expect(h.get.mock.calls.some((call) => call[0] === PLAN_PATH)).toBe(false);
  });
});
