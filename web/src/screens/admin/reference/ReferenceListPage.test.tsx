import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import type { RefListOut, RefRowOut } from "../../../api/adminReference";
import { ReferenceListPage } from "./ReferenceListPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as ChecklistListPage.test.tsx does).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), confirm: vi.fn() }));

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

vi.mock("../../../widgets/confirm", () => ({ confirm: (...args: unknown[]) => h.confirm(...args) }));

const LIST_PATH = "/api/v1/admin-reference/{kind}";
const DELETE_PATH = "/api/v1/admin-reference/{kind}/{pk}/delete";

let rows: RefRowOut[] = [];
let flags = { can_add: true, can_change: true, can_delete: true };
let listStatus = 200;
// What the next POST answers, by its path.
let postAnswer: (path: string) => unknown = () => ({ ok: true, id: 1, form_errors: [], field_errors: {} });

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function listing(): RefListOut {
  return { rows, ...flags };
}

const DEPARTMENTS: RefRowOut[] = [
  { id: 1, name: "Санхүү", active: true, used: true },
  { id: 2, name: "Нярав", active: false, used: false },
];

function renderPage(kind: "departments" | "positions" = "departments") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/admin-app/${kind}/`]}>
        <ReferenceListPage kind={kind} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function nameBox(): HTMLInputElement {
  return screen.getByLabelText("Нэр *") as HTMLInputElement;
}

function rowOf(name: string): HTMLElement {
  const row = screen.getByText(name).closest("li");
  if (row === null) throw new Error(`no row for ${name}`);
  return row;
}

describe("ReferenceListPage", () => {
  beforeEach(() => {
    rows = DEPARTMENTS.map((row) => ({ ...row }));
    flags = { can_add: true, can_change: true, can_delete: true };
    listStatus = 200;
    postAnswer = () => ({ ok: true, id: 1, form_errors: [], field_errors: {} });
    h.get.mockReset();
    h.post.mockReset();
    h.confirm.mockReset();
    h.confirm.mockResolvedValue(true);
    h.get.mockImplementation(async (path: string, options?: { params?: { query?: unknown } }) => {
      if (path !== LIST_PATH) return { data: undefined, error: {}, response: { ok: false, status: 404 } };
      if ((options?.params?.query as { q?: string } | undefined)?.q === "ждет") return new Promise(() => {});
      if (listStatus !== 200) return { data: undefined, error: {}, response: { ok: false, status: listStatus } };
      return ok(listing());
    });
    h.post.mockImplementation(async (path: string) => ok(postAnswer(path)));
  });

  afterEach(() => {
    cleanup();
    document.title = "";
  });

  it("add posts name and active, and the new row shows after the refetch", async () => {
    postAnswer = (path) => {
      if (path === LIST_PATH) rows = [...rows, { id: 3, name: "Маркетинг", active: true, used: false }];
      return { ok: true, id: 3, form_errors: [], field_errors: {} };
    };
    renderPage();
    await screen.findByText("Санхүү");
    fireEvent.click(screen.getByRole("button", { name: "Нэмэх" }));
    fireEvent.change(nameBox(), { target: { value: "Маркетинг" } });
    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));

    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(h.post.mock.calls[0][0]).toBe(LIST_PATH);
    expect(h.post.mock.calls[0][1]).toMatchObject({
      params: { path: { kind: "departments" } },
      body: { name: "Маркетинг", active: true },
    });
    expect(await screen.findByText("Маркетинг")).toBeTruthy();
  });

  it("a blank name shows the message under the box, sends nothing and keeps the form open", async () => {
    renderPage();
    await screen.findByText("Санхүү");
    fireEvent.click(screen.getByRole("button", { name: "Нэмэх" }));
    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));

    expect(h.post).not.toHaveBeenCalled();
    expect(screen.getByText("Нэр хоосон байж болохгүй.")).toBeTruthy();
    expect(nameBox()).toBeTruthy();
  });

  it("a refused name shows the server message under the box and keeps the typed name", async () => {
    postAnswer = () => ({ ok: false, id: null, form_errors: [], field_errors: { name: ["Нэр хэт урт байна."] } });
    renderPage();
    await screen.findByText("Санхүү");
    fireEvent.click(screen.getByRole("button", { name: "Нэмэх" }));
    fireEvent.change(nameBox(), { target: { value: "Хэт урт нэр" } });
    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));

    expect(await screen.findByText("Нэр хэт урт байна.")).toBeTruthy();
    expect(nameBox().value).toBe("Хэт урт нэр");
  });

  it("a used row has no Устгах button; an unused row has one", async () => {
    renderPage();
    await screen.findByText("Санхүү");
    expect(within(rowOf("Санхүү")).queryByRole("button", { name: "Устгах" })).toBeNull();
    expect(within(rowOf("Нярав")).getByRole("button", { name: "Устгах" })).toBeTruthy();
  });

  it("a refused delete shows the message under the row and keeps the row", async () => {
    postAnswer = (path) =>
      path === DELETE_PATH
        ? { ok: false, form_errors: ["Энэ утга ашиглагдаж байна."] }
        : { ok: true, id: 2, form_errors: [], field_errors: {} };
    renderPage();
    await screen.findByText("Нярав");
    fireEvent.click(within(rowOf("Нярав")).getByRole("button", { name: "Устгах" }));

    expect(await screen.findByText("Энэ утга ашиглагдаж байна.")).toBeTruthy();
    expect(h.confirm).toHaveBeenCalledWith("Устгах уу?");
    expect(h.post.mock.calls[0][0]).toBe(DELETE_PATH);
    expect(h.post.mock.calls[0][1]).toMatchObject({ params: { path: { kind: "departments", pk: 2 } } });
    expect(screen.getByText("Нярав")).toBeTruthy();
  });

  it("a view-only user sees no Нэмэх, Засах or Устгах", async () => {
    flags = { can_add: false, can_change: false, can_delete: false };
    renderPage();
    await screen.findByText("Санхүү");
    expect(screen.queryByRole("button", { name: "Нэмэх" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Засах" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Устгах" })).toBeNull();
  });

  it("only one row is edited at a time", async () => {
    renderPage();
    await screen.findByText("Санхүү");
    fireEvent.click(within(rowOf("Санхүү")).getByRole("button", { name: "Засах" }));
    expect(nameBox().value).toBe("Санхүү");

    fireEvent.click(within(rowOf("Нярав")).getByRole("button", { name: "Засах" }));
    expect(screen.getAllByRole("button", { name: "Хадгалах" })).toHaveLength(1);
    expect(nameBox().value).toBe("Нярав");
  });

  it("switching away from a changed row asks first, and a no keeps the typed text", async () => {
    renderPage();
    await screen.findByText("Санхүү");
    fireEvent.click(within(rowOf("Санхүү")).getByRole("button", { name: "Засах" }));
    fireEvent.change(nameBox(), { target: { value: "Санхүү Х" } });
    h.confirm.mockResolvedValueOnce(false);

    fireEvent.click(within(rowOf("Нярав")).getByRole("button", { name: "Засах" }));
    await waitFor(() => expect(h.confirm).toHaveBeenCalledTimes(1));
    expect(nameBox().value).toBe("Санхүү Х");
  });

  it("both kinds render the same component with their own titles", async () => {
    const first = renderPage("positions");
    expect(await screen.findByRole("heading", { name: "Албан тушаалууд" })).toBeTruthy();
    await waitFor(() => expect(document.title).toBe("Албан тушаалууд · MACS Human Capital"));
    first.unmount();

    renderPage("departments");
    expect(await screen.findByRole("heading", { name: "Хэлтсүүд" })).toBeTruthy();
    await waitFor(() => expect(document.title).toBe("Хэлтсүүд · MACS Human Capital"));
  });

  it("a typed add form stays on screen with its text while a new search is pending", async () => {
    renderPage();
    await screen.findByText("Санхүү");
    fireEvent.click(screen.getByRole("button", { name: "Нэмэх" }));
    fireEvent.change(nameBox(), { target: { value: "Маркетинг" } });

    fireEvent.change(screen.getByLabelText("Хайх"), { target: { value: "ждет" } });
    await waitFor(() => expect(h.get.mock.calls.some((call) => (call[1] as { params: { query: { q: string } } }).params.query.q === "ждет")).toBe(true));
    expect(nameBox().value).toBe("Маркетинг");
    expect(screen.getByText("Санхүү")).toBeTruthy();
  });

  it("the row buttons are at least 44 px high (min-h-11) for a 375 px phone", async () => {
    renderPage();
    await screen.findByText("Санхүү");
    expect(screen.getByRole("button", { name: "Нэмэх" }).className).toContain("min-h-11");
    expect(within(rowOf("Санхүү")).getByRole("button", { name: "Засах" }).className).toContain("min-h-11");
    expect(within(rowOf("Нярав")).getByRole("button", { name: "Устгах" }).className).toContain("min-h-11");
  });
});
