import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { api } from "./api/client";
import type { RoleFormOut, UserFormOut } from "./api/adminAccounts";

// The meta request never answers here: RequireAuth would then show only the bare shell background. The route tests
// need the page content, so the guard and the shell frame are passed through and the two screens are stubs.
vi.mock("./api/client", () => ({
  api: { GET: vi.fn(() => new Promise(() => {})) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => ""),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

vi.mock("./shell/RequireAuth", () => ({
  RequireAuth: ({ children }: { children: ReactNode }) => children,
}));

vi.mock("./shell/AppShell", async () => {
  const { Outlet } = await import("react-router");
  return { AppShell: () => <div data-testid="app-shell"><Outlet /></div> };
});

vi.mock("./screens/hire/HirePage", () => ({
  HirePage: () => <p>stub: HirePage</p>,
}));

vi.mock("./screens/employee/EmployeePage", () => ({
  EmployeePage: () => <p>stub: EmployeePage</p>,
}));

// The step 7d admin pages and the two generic admin screens are stubs here: these tests check which page each route
// picks, and each page has its own test file.
vi.mock("./screens/admin/AdminListPage", () => ({
  AdminListPage: () => <p>stub: AdminListPage</p>,
}));

vi.mock("./screens/admin/review/ReviewListPage", () => ({
  ReviewListPage: () => <p>stub: ReviewListPage</p>,
}));

vi.mock("./screens/admin/assistant/AssistantSettingsPage", () => ({
  AssistantSettingsPage: () => <p>stub: AssistantSettingsPage</p>,
}));

vi.mock("./screens/admin/assistant/HelpExampleFormPage", () => ({
  HelpExampleFormPage: () => <p>stub: HelpExampleFormPage</p>,
}));

vi.mock("./screens/admin/mcp/IssueTokenPage", () => ({
  IssueTokenPage: () => <p>stub: IssueTokenPage</p>,
}));

describe("admin assistant and MCP routes (step 7d)", () => {
  afterEach(() => {
    cleanup();
  });

  function renderAt(path: string) {
    return render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={[path]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
  }

  it("renders the assistant settings page at /admin-app/assistant-settings/", () => {
    renderAt("/admin-app/assistant-settings/");
    expect(screen.getByText("stub: AssistantSettingsPage")).toBeTruthy();
    expect(screen.queryByText("stub: AdminListPage")).toBeNull();
  });

  it("renders the help example add form at /admin-app/help-examples/new/, not the generic form", () => {
    renderAt("/admin-app/help-examples/new/");
    expect(screen.getByText("stub: HelpExampleFormPage")).toBeTruthy();
  });

  it("renders the help example edit form at /admin-app/help-examples/12/, not the generic form", () => {
    renderAt("/admin-app/help-examples/12/");
    expect(screen.getByText("stub: HelpExampleFormPage")).toBeTruthy();
  });

  it("renders the token issue form at /admin-app/mcp-tokens/new/", () => {
    renderAt("/admin-app/mcp-tokens/new/");
    expect(screen.getByText("stub: IssueTokenPage")).toBeTruthy();
  });

  it.each(["help-questions", "help-examples", "verified-queries", "saved-tables", "mcp-tokens", "mcp-calls"])(
    "renders the review list at /admin-app/%s/",
    (slug) => {
      renderAt(`/admin-app/${slug}/`);
      expect(screen.getByText("stub: ReviewListPage")).toBeTruthy();
      expect(screen.queryByText("stub: AdminListPage")).toBeNull();
    },
  );

  it("still renders the generic list at /admin-app/recruitment-settings/", () => {
    renderAt("/admin-app/recruitment-settings/");
    expect(screen.getByText("stub: AdminListPage")).toBeTruthy();
    expect(screen.queryByText("stub: ReviewListPage")).toBeNull();
  });
});

// npm test runs from web/, so process.cwd() is the web/ folder.
const basePath = resolve(process.cwd(), "../app/templates/base.html");
const indexPath = resolve(process.cwd(), "index.html");

describe("App", () => {
  afterEach(() => {
    cleanup();
  });

  it("sets the document language to mn", () => {
    const client = new QueryClient();
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(document.documentElement.lang).toBe("mn");
  });

  it("renders HirePage at /employees/new/ (static segment wins over /employees/:pk/)", () => {
    const client = new QueryClient();
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/employees/new/"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText("stub: HirePage")).toBeTruthy();
    expect(screen.queryByText("stub: EmployeePage")).toBeNull();
  });

  it("the report print page at /reports/:key/print/ is outside the app shell, while the report page stays inside it", () => {
    const printClient = new QueryClient();
    const { unmount } = render(
      <QueryClientProvider client={printClient}>
        <MemoryRouter initialEntries={["/reports/staff-list/print/?sel=abc"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.queryByTestId("app-shell")).toBeNull();
    expect(screen.getByRole("button", { name: "Хэвлэх" })).toBeTruthy();
    unmount();

    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/reports/staff-list/"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByTestId("app-shell")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Хэвлэх" })).toBeNull();
  });

  it("renders the order print page at /employees/orders/print/ with its heading", () => {
    const client = new QueryClient();
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/employees/orders/print/"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByRole("heading", { level: 1, name: "Хүний нөөцийн тушаалууд" })).toBeTruthy();
  });

  it("the print page is outside the app shell, while the order register is inside it", () => {
    const printClient = new QueryClient();
    const { unmount } = render(
      <QueryClientProvider client={printClient}>
        <MemoryRouter initialEntries={["/employees/orders/print/"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.queryByTestId("app-shell")).toBeNull();
    expect(screen.queryByRole("navigation")).toBeNull();
    unmount();

    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/employees/orders/"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByTestId("app-shell")).toBeTruthy();
  });

  it("renders the admin home at /admin-app/ with its heading, inside the app shell", () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/admin-app/"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByTestId("app-shell")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1, name: "Админ хэсэг" })).toBeTruthy();
  });

  it("still renders EmployeePage at /employees/12/", () => {
    const client = new QueryClient();
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/employees/12/"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText("stub: EmployeePage")).toBeTruthy();
    expect(screen.queryByText("stub: HirePage")).toBeNull();
  });
});

// The admin account pages (step 7b). The list pages draw their heading at once; the two form pages draw their tab or
// name box only after the form GET answers, so that one path is answered here and every other request stays open.
const OK = (data: unknown) => Promise.resolve({ data, error: undefined, response: { ok: true, status: 200 } });

function userForm(overrides: Partial<UserFormOut> = {}): UserFormOut {
  return {
    id: 5,
    title: "Бат Болд",
    username: "bat",
    first_name: "Бат",
    last_name: "Болд",
    email: "bat@example.com",
    is_active: true,
    is_staff: true,
    is_superuser: false,
    flags_locked: false,
    flags_note: "",
    can_set_superuser: true,
    can_change: true,
    can_delete: true,
    is_new: false,
    last_login: "2026-11-30T09:15:00+08:00",
    date_joined: "2026-01-02T10:00:00+08:00",
    group_ids: [],
    permission_ids: [],
    roles: [],
    cards: [],
    branches: [],
    departments: [],
    scope: { limited: false, branch_ids: [], department_ids: [], include_sub_departments: false, own_team: false },
    ...overrides,
  };
}

function roleForm(overrides: Partial<RoleFormOut> = {}): RoleFormOut {
  return {
    id: 5,
    label: "Тайлангийн бүлэг",
    name: "Тайланч",
    builtin: false,
    is_new: false,
    can_change: true,
    can_delete: true,
    user_count: 0,
    permission_ids: [],
    cards: [],
    ...overrides,
  };
}

function answerAccountForms(path: string) {
  if (path === "/api/v1/admin-users/form") {
    return OK(userForm({ id: null, title: "Шинэ хэрэглэгч", username: "", is_new: true, last_login: "" }));
  }
  if (path === "/api/v1/admin-roles/form") {
    return OK(roleForm({ id: null, label: "Шинэ бүлэг", name: "", is_new: true }));
  }
  return new Promise(() => {});
}

describe("admin account pages (step 7b)", () => {
  afterEach(() => {
    cleanup();
    vi.mocked(api.GET).mockImplementation((() => new Promise(() => {})) as never);
  });

  it("renders the user list at /admin-app/users/ with its own heading", () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/admin-app/users/"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByRole("heading", { level: 1, name: "Хэрэглэгчид" })).toBeTruthy();
  });

  it("renders the role list at /admin-app/roles/ with its own heading", () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/admin-app/roles/"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByRole("heading", { level: 1, name: "Эрхийн бүлгүүд" })).toBeTruthy();
  });

  it("renders the user form at /admin-app/users/new/ with its personal tab", async () => {
    vi.mocked(api.GET).mockImplementation(answerAccountForms as never);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/admin-app/users/new/"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole("tab", { name: "Хувийн мэдээлэл" })).toBeTruthy();
  });

  it("renders the role form at /admin-app/roles/new/ with its name box", async () => {
    vi.mocked(api.GET).mockImplementation(answerAccountForms as never);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/admin-app/roles/new/"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByLabelText("Нэр *")).toBeTruthy();
  });
});

describe("index.html", () => {
  it("contains the pre-paint theme snippet from base.html line 7 verbatim", () => {
    const snippet = readFileSync(basePath, "utf8").split(/\r?\n/)[6];
    expect(snippet).toContain("<script>(function(){var t;");
    const index = readFileSync(indexPath, "utf8");
    expect(index).toContain(snippet);
  });
});
