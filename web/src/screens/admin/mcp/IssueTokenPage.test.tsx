import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router";
import { IssueTokenPage } from "./IssueTokenPage";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

function answer(status: number, data: unknown) {
  return {
    data: status < 300 ? data : undefined,
    error: status < 300 ? undefined : data,
    response: new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json" } }),
  };
}

const RAW = "mhc_abcdRAW1234567";
const FORM = { can_add: true, users: [{ value: "3", label: "anna.b" }] };

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/admin-app/mcp-tokens/new/" element={<IssueTokenPage />} />
          <Route path="/admin-app/mcp-tokens/" element={<div>list</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function pickUserAndName(name: string) {
  fireEvent.change(document.querySelector('select[name="user"]') as HTMLSelectElement, { target: { value: "3" } });
  fireEvent.change(screen.getByLabelText(/Нэр/), { target: { value: name } });
}

const PLAN_PATH = "/api/v1/admin-mcp/plan";
const LOADING_TEXT = "Ачаалж байна…";
const NOTICE_TITLE = "Таны багцад AI холболт ороогүй байна";

// The GET answers by path: the issue form and the plan are separate reads. A test changes planAnswer or formAnswer.
let planAnswer: () => unknown;
let formAnswer: () => unknown;

beforeEach(() => {
  h.get.mockReset();
  h.post.mockReset();
  planAnswer = () => answer(200, { in_plan: true });
  formAnswer = () => answer(200, FORM);
  h.get.mockImplementation((path: string) => (path === PLAN_PATH ? planAnswer() : formAnswer()));
});

afterEach(() => {
  cleanup();
});

describe("IssueTokenPage", () => {
  it("shows the raw token once after issue, and not after leaving and coming back", async () => {
    h.post.mockResolvedValue(
      answer(200, { ok: true, id: 7, prefix: "mhc_abcd", token: RAW, field_errors: {}, form_errors: [] }),
    );
    const first = renderAt("/admin-app/mcp-tokens/new/");
    await screen.findByLabelText(/Нэр/);
    pickUserAndName("Claude Desktop");
    fireEvent.click(screen.getByRole("button", { name: "Токен үүсгэх" }));
    expect(await screen.findByText(RAW)).toBeTruthy();
    expect((h.post.mock.calls[0][1] as { body: unknown }).body).toEqual({ user_id: 3, name: "Claude Desktop" });

    fireEvent.click(screen.getByRole("button", { name: "Болсон" }));
    await waitFor(() => expect(screen.getByText("list")).toBeTruthy());
    expect(document.body.textContent).not.toContain(RAW);
    first.unmount();

    renderAt("/admin-app/mcp-tokens/new/");
    await screen.findByLabelText(/Нэр/);
    expect(document.body.innerHTML).not.toContain(RAW);
  });

  it("a refused issue keeps the typed name and shows the field error", async () => {
    h.post.mockResolvedValue(
      answer(200, {
        ok: false,
        field_errors: { name: ["Нэр хоосон байна."] },
        form_errors: [],
        id: null,
        prefix: null,
        token: null,
      }),
    );
    renderAt("/admin-app/mcp-tokens/new/");
    await screen.findByLabelText(/Нэр/);
    pickUserAndName("  ");
    fireEvent.click(screen.getByRole("button", { name: "Токен үүсгэх" }));
    expect(await screen.findByText("Нэр хоосон байна.")).toBeTruthy();
    expect((screen.getByLabelText(/Нэр/) as HTMLInputElement).value).toBe("  ");
  });

  it("a user who may not add sees no issue button", async () => {
    formAnswer = () => answer(200, { can_add: false, users: [] });
    renderAt("/admin-app/mcp-tokens/new/");
    await screen.findByText(/Токен үүсгэх эрх танд алга/);
    expect(screen.queryByRole("button", { name: "Токен үүсгэх" })).toBeNull();
  });
});

describe("IssueTokenPage and the AI холболт plan", () => {
  it("in plan: the form shows as before and no notice", async () => {
    renderAt("/admin-app/mcp-tokens/new/");
    await screen.findByLabelText(/Нэр/);
    expect(screen.queryByText(NOTICE_TITLE)).toBeNull();
    expect(screen.getByRole("button", { name: "Токен үүсгэх" })).toBeTruthy();
  });

  it("not in plan: the notice shows with one link back, and the form is not drawn", async () => {
    planAnswer = () => answer(200, { in_plan: false });
    renderAt("/admin-app/mcp-tokens/new/");
    expect(await screen.findByRole("heading", { name: NOTICE_TITLE })).toBeTruthy();
    expect(screen.queryByLabelText(/Нэр/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Токен үүсгэх" })).toBeNull();
    expect((screen.getByRole("link", { name: "Буцах" }) as HTMLAnchorElement).getAttribute("href")).toBe(
      "/admin-app/mcp-tokens/",
    );
  });

  it("while the plan loads: the loading line shows and the form is not drawn", async () => {
    planAnswer = () => new Promise(() => undefined);
    renderAt("/admin-app/mcp-tokens/new/");
    expect(await screen.findByText(LOADING_TEXT)).toBeTruthy();
    expect(screen.queryByLabelText(/Нэр/)).toBeNull();
    expect(screen.queryByText(NOTICE_TITLE)).toBeNull();
  });

  it("when the plan read fails: the form shows as before (the server still refuses)", async () => {
    planAnswer = () => answer(403, { field_errors: {}, form_errors: [] });
    renderAt("/admin-app/mcp-tokens/new/");
    expect(await screen.findByLabelText(/Нэр/)).toBeTruthy();
    expect(screen.queryByText(NOTICE_TITLE)).toBeNull();
  });

  it("an issue refused as not_in_plan switches to the notice", async () => {
    h.post.mockResolvedValue(
      answer(403, {
        field_errors: {},
        form_errors: ["Таны багцад AI холболт багтаагүй."],
        code: "not_in_plan",
      }),
    );
    renderAt("/admin-app/mcp-tokens/new/");
    await screen.findByLabelText(/Нэр/);
    pickUserAndName("Claude Desktop");
    fireEvent.click(screen.getByRole("button", { name: "Токен үүсгэх" }));
    expect(await screen.findByRole("heading", { name: NOTICE_TITLE })).toBeTruthy();
    expect(screen.queryByLabelText(/Нэр/)).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
