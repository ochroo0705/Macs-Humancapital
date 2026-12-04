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

beforeEach(() => {
  h.get.mockReset();
  h.post.mockReset();
  h.get.mockResolvedValue(answer(200, FORM));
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
    h.get.mockResolvedValue(answer(200, { can_add: false, users: [] }));
    renderAt("/admin-app/mcp-tokens/new/");
    await screen.findByText(/Токен үүсгэх эрх танд алга/);
    expect(screen.queryByRole("button", { name: "Токен үүсгэх" })).toBeNull();
  });
});
