import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import type { AdminFormOut } from "../../api/adminPanel";
import { setUnsaved } from "../../lib/unsaved";
import { AdminFormPage } from "./AdminFormPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as in AdminListPage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), confirm: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));
vi.mock("../../widgets/confirm", () => ({ confirm: (...args: unknown[]) => h.confirm(...args) }));

// A form as the server gives it; a test changes only what it needs.
function formAnswer(overrides: Partial<AdminFormOut> = {}): AdminFormOut {
  return {
    id: 4,
    title: "Хүсэлт 4",
    is_new: false,
    can_change: true,
    can_delete: true,
    fields: [
      { name: "name", label: "Нэр", kind: "text", required: true, help: "", choices: [], value: "Бат", readonly: false },
      { name: "note", label: "Тэмдэглэл", kind: "textarea", required: false, help: "", choices: [], value: "", readonly: false },
      { name: "brackets", label: "Дүрэм", kind: "json", required: false, help: "", choices: [], value: "[]", readonly: false },
      {
        name: "made_at",
        label: "Үүссэн",
        kind: "datetime",
        required: false,
        help: "",
        choices: [],
        value: "2026-11-30T09:05:00",
        readonly: true,
      },
    ],
    ...overrides,
  };
}

let form: AdminFormOut = formAnswer();
// What the stubbed POST answers; a test replaces it.
let saveAnswer: () => Promise<unknown> = async () => ok({ ok: true, id: 4, field_errors: {}, form_errors: [] });

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

// Shows the router's address, so a test can read where the page went.
function Probe() {
  const location = useLocation();
  return <div data-testid="loc">{location.pathname}</div>;
}

function renderPage(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/admin-app/:slug/new/" element={<AdminFormPage />} />
          <Route path="/admin-app/:slug/:pk/" element={<AdminFormPage />} />
          <Route path="/admin-app/:slug/" element={<div>list</div>} />
          <Route path="/admin-app/" element={<div>home</div>} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function location(): string {
  return screen.getByTestId("loc").textContent ?? "";
}

function saveButton() {
  return screen.queryByRole("button", { name: "Хадгалах" });
}

describe("AdminFormPage", () => {
  beforeEach(() => {
    form = formAnswer();
    saveAnswer = async () => ok({ ok: true, id: 4, field_errors: {}, form_errors: [] });
    h.get.mockReset();
    h.post.mockReset();
    h.confirm.mockReset();
    h.get.mockImplementation(async (path: string) => {
      if (path !== "/api/v1/admin-panel/{slug}/form") return { data: undefined, error: {}, response: { ok: false, status: 404 } };
      return ok(form);
    });
    h.post.mockImplementation(async () => saveAnswer());
  });

  afterEach(() => {
    cleanup();
    setUnsaved("admin-form", false);
    document.title = "";
  });

  it("draws the title, the boxes with their values and the save button", async () => {
    renderPage("/admin-app/demo-request/4/");
    expect(await screen.findByRole("heading", { name: "Хүсэлт 4" })).toBeTruthy();
    expect((screen.getByLabelText("Нэр *") as HTMLInputElement).value).toBe("Бат");
    expect(saveButton()).toBeTruthy();
    expect(screen.getByText("2026-11-30 09:05")).toBeTruthy();
  });

  it("keeps the typed invalid JSON, sends nothing and shows the error on the box", async () => {
    renderPage("/admin-app/demo-request/4/");
    const box = (await screen.findByLabelText("Дүрэм")) as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: "{oops" } });
    fireEvent.click(saveButton()!);
    expect(await screen.findByText("JSON буруу байна.")).toBeTruthy();
    expect(h.post).not.toHaveBeenCalled();
    expect((screen.getByLabelText("Дүрэм") as HTMLTextAreaElement).value).toBe("{oops");
  });

  it("saves every writable box, the edited and the untouched ones", async () => {
    renderPage("/admin-app/demo-request/4/");
    fireEvent.change(await screen.findByLabelText("Нэр *"), { target: { value: "Болд" } });
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/admin-panel/{slug}/{pk}");
    expect(h.post.mock.calls[0][1]).toMatchObject({
      body: { values: { name: "Болд", note: "", brackets: "[]" } },
    });
    expect(h.post.mock.calls[0][1].body.values).not.toHaveProperty("made_at");
  });

  it("shows the field errors of a refused save and keeps the typed values", async () => {
    saveAnswer = async () => ok({ ok: false, id: null, field_errors: { name: ["Нэр давтагдсан байна."] }, form_errors: [] });
    renderPage("/admin-app/demo-request/4/");
    fireEvent.change(await screen.findByLabelText("Нэр *"), { target: { value: "Болд" } });
    fireEvent.click(saveButton()!);
    expect(await screen.findByText("Нэр давтагдсан байна.")).toBeTruthy();
    expect((screen.getByLabelText("Нэр *") as HTMLInputElement).value).toBe("Болд");
  });

  it("sends nothing on a second click while the save is pending", async () => {
    let finish: (value: unknown) => void = () => {};
    saveAnswer = () => new Promise((resolve) => (finish = resolve));
    renderPage("/admin-app/demo-request/4/");
    fireEvent.change(await screen.findByLabelText("Нэр *"), { target: { value: "Болд" } });
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    // The button is disabled now, so a click would not reach the handler; a submit of the form does, and only the
    // in-flight ref can stop it.
    fireEvent.submit(saveButton()!.closest("form")!);
    finish(ok({ ok: true, id: 4, field_errors: {}, form_errors: [] }));
    expect(await screen.findByText("Хадгалагдлаа")).toBeTruthy();
    expect(h.post).toHaveBeenCalledTimes(1);
  });

  it("sends a blank JSON box as empty text when the field is not required", async () => {
    renderPage("/admin-app/demo-request/4/");
    fireEvent.change(await screen.findByLabelText("Дүрэм"), { target: { value: "" } });
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(h.post.mock.calls[0][1].body.values).toMatchObject({ brackets: "" });
    expect(screen.queryByText("JSON буруу байна.")).toBeNull();
  });

  it("stays on the page after a saved edit", async () => {
    renderPage("/admin-app/demo-request/4/");
    fireEvent.change(await screen.findByLabelText("Нэр *"), { target: { value: "Болд" } });
    fireEvent.click(saveButton()!);
    expect(await screen.findByText("Хадгалагдлаа")).toBeTruthy();
    expect(location()).toBe("/admin-app/demo-request/4/");
  });

  it("navigates to the new row's page after a saved add", async () => {
    form = formAnswer({ id: null, is_new: true, can_delete: false, fields: [formAnswer().fields[0]] });
    saveAnswer = async () => ok({ ok: true, id: 12, field_errors: {}, form_errors: [] });
    renderPage("/admin-app/demo-request/new/");
    fireEvent.change(await screen.findByLabelText("Нэр *"), { target: { value: "Шинэ" } });
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(location()).toBe("/admin-app/demo-request/12/"));
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/admin-panel/{slug}");
  });

  it("redirects the add route of a singleton that already has its row", async () => {
    form = formAnswer({ id: 7, is_new: false });
    renderPage("/admin-app/settings-one/new/");
    await waitFor(() => expect(location()).toBe("/admin-app/settings-one/7/"));
  });

  it("hides the save button of a read-only form", async () => {
    form = formAnswer({ can_change: false, can_delete: false });
    renderPage("/admin-app/demo-request/4/");
    expect(await screen.findByRole("heading", { name: "Хүсэлт 4" })).toBeTruthy();
    expect(saveButton()).toBeNull();
  });

  it("hides the delete button when the user may not delete", async () => {
    form = formAnswer({ can_delete: false });
    renderPage("/admin-app/demo-request/4/");
    await screen.findByRole("heading", { name: "Хүсэлт 4" });
    expect(screen.queryByRole("button", { name: "Устгах" })).toBeNull();
  });

  it("deletes after the confirm question and goes back to the list", async () => {
    h.confirm.mockResolvedValue(true);
    h.post.mockImplementation(async () => ok({ ok: true }));
    renderPage("/admin-app/demo-request/4/");
    fireEvent.click(await screen.findByRole("button", { name: "Устгах" }));
    await waitFor(() => expect(location()).toBe("/admin-app/demo-request/"));
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/admin-panel/{slug}/{pk}/delete");
  });

  it("asks before leaving with unsaved edits and stays when the user refuses", async () => {
    h.confirm.mockResolvedValue(false);
    renderPage("/admin-app/demo-request/4/");
    fireEvent.change(await screen.findByLabelText("Нэр *"), { target: { value: "Болд" } });
    fireEvent.click(screen.getByRole("link", { name: "Админ хэсэг" }));
    await waitFor(() => expect(h.confirm).toHaveBeenCalledTimes(1));
    expect(location()).toBe("/admin-app/demo-request/4/");
  });
});
