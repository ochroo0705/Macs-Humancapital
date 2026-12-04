import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import type { RoleFormOut } from "../../../api/adminAccounts";
import { setUnsaved } from "../../../lib/unsaved";
import { RoleFormPage } from "./RoleFormPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as in AdminFormPage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), confirm: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));
vi.mock("../../../widgets/confirm", () => ({ confirm: (...args: unknown[]) => h.confirm(...args) }));

// The hook retries a 500 with back-off (retryMe). The tests answer at once: no retry here.
vi.mock("../../../api/me", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../../api/me")>()),
  retryMe: () => false,
}));

// A role form as the server gives it; a test changes only what it needs.
function roleAnswer(overrides: Partial<RoleFormOut> = {}): RoleFormOut {
  return {
    id: 5,
    label: "Тайлангийн бүлэг",
    name: "Тайланч",
    builtin: false,
    is_new: false,
    can_change: true,
    can_delete: true,
    user_count: 0,
    permission_ids: [2],
    cards: [
      {
        label: "Ажилтан",
        items: [
          { id: 1, label: "Харах", help: "" },
          { id: 2, label: "Засах", help: "" },
        ],
      },
      { label: "Чөлөө", items: [{ id: 3, label: "Хүсэлт", help: "" }] },
    ],
    ...overrides,
  };
}

const BUILTIN_HELP = "Үндсэн эрхийн бүлгийн нэрийг өөрчилж болохгүй.";
const IN_USE_LINE = "Энэ бүлэгт хэрэглэгч байгаа тул устгах боломжгүй.";

let form: RoleFormOut = roleAnswer();
// What the stubbed form GET answers: a body, or a refusal status (403, 404, 500).
let formStatus = 200;
// What the stubbed POST answers; a test replaces it.
let saveAnswer: () => Promise<unknown> = async () => ok({ ok: true, id: 5, field_errors: {}, form_errors: [] });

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
          <Route path="/admin-app/roles/new/" element={<RoleFormPage />} />
          <Route path="/admin-app/roles/:pk/" element={<RoleFormPage />} />
          <Route path="/admin-app/roles/" element={<div>list</div>} />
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

describe("RoleFormPage", () => {
  beforeEach(() => {
    form = roleAnswer();
    formStatus = 200;
    saveAnswer = async () => ok({ ok: true, id: 5, field_errors: {}, form_errors: [] });
    h.get.mockReset();
    h.post.mockReset();
    h.confirm.mockReset();
    h.get.mockImplementation(async (path: string) => {
      if (path !== "/api/v1/admin-roles/form") return { data: undefined, error: {}, response: { ok: false, status: 404 } };
      if (formStatus !== 200) {
        return { data: undefined, error: {}, response: { ok: false, status: formStatus } };
      }
      return ok(form);
    });
    h.post.mockImplementation(async () => saveAnswer());
  });

  afterEach(() => {
    cleanup();
    setUnsaved("role-form", false);
    document.title = "";
  });

  it("draws the heading, the name box and the permission picker of the role", async () => {
    renderPage("/admin-app/roles/5/");
    expect(await screen.findByRole("heading", { name: "Тайлангийн бүлэг" })).toBeTruthy();
    expect((screen.getByLabelText("Нэр *") as HTMLInputElement).value).toBe("Тайланч");
    expect(screen.getByLabelText("Харах")).toBeTruthy();
  });

  it("a built-in role has no name box, only its name as text with the help line", async () => {
    form = roleAnswer({ builtin: true, name: "Admin", label: "Үндсэн бүлэг" });
    renderPage("/admin-app/roles/5/");
    expect(await screen.findByRole("heading", { name: "Үндсэн бүлэг" })).toBeTruthy();
    expect(screen.queryByLabelText("Нэр *")).toBeNull();
    expect(screen.getByText("Admin")).toBeTruthy();
    expect(screen.getByText(BUILTIN_HELP)).toBeTruthy();
  });

  it("a refused save shows field_errors.name and keeps the typed text", async () => {
    saveAnswer = async () => ok({ ok: false, id: null, field_errors: { name: ["Нэр давтагдсан байна."] }, form_errors: [] });
    renderPage("/admin-app/roles/5/");
    fireEvent.change(await screen.findByLabelText("Нэр *"), { target: { value: "Болд" } });
    fireEvent.click(saveButton()!);
    expect(await screen.findByText("Нэр давтагдсан байна.")).toBeTruthy();
    expect((screen.getByLabelText("Нэр *") as HTMLInputElement).value).toBe("Болд");
  });

  it("shows field_errors.permission_ids under the picker", async () => {
    saveAnswer = async () =>
      ok({ ok: false, id: null, field_errors: { permission_ids: ["Эрх буруу байна."] }, form_errors: [] });
    renderPage("/admin-app/roles/5/");
    fireEvent.click(await screen.findByLabelText("Харах"));
    fireEvent.click(saveButton()!);
    expect(await screen.findByText("Эрх буруу байна.")).toBeTruthy();
  });

  it("sends the ticked permission ids as they are, sorted", async () => {
    renderPage("/admin-app/roles/5/");
    fireEvent.click(await screen.findByLabelText("Харах"));
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/admin-roles/{pk}");
    expect(h.post.mock.calls[0][1]).toMatchObject({ body: { name: "Тайланч", permission_ids: [1, 2] } });
  });

  it("sends nothing on a second click while the save is pending", async () => {
    let finish: (value: unknown) => void = () => {};
    saveAnswer = () => new Promise((resolve) => (finish = resolve));
    renderPage("/admin-app/roles/5/");
    fireEvent.change(await screen.findByLabelText("Нэр *"), { target: { value: "Болд" } });
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    // The button is disabled now, so a click would not reach the handler; a submit of the form does, and only the
    // in-flight ref can stop it.
    fireEvent.submit(saveButton()!.closest("form")!);
    finish(ok({ ok: true, id: 5, field_errors: {}, form_errors: [] }));
    expect(await screen.findByText("Хадгалагдлаа")).toBeTruthy();
    expect(h.post).toHaveBeenCalledTimes(1);
  });

  it("stays on the page after a saved edit", async () => {
    renderPage("/admin-app/roles/5/");
    fireEvent.change(await screen.findByLabelText("Нэр *"), { target: { value: "Болд" } });
    fireEvent.click(saveButton()!);
    expect(await screen.findByText("Хадгалагдлаа")).toBeTruthy();
    expect(location()).toBe("/admin-app/roles/5/");
  });

  it("delete is hidden for a built-in role", async () => {
    form = roleAnswer({ builtin: true, name: "Admin", label: "Үндсэн бүлэг" });
    renderPage("/admin-app/roles/5/");
    await screen.findByRole("heading", { name: "Үндсэн бүлэг" });
    expect(screen.queryByRole("button", { name: "Устгах" })).toBeNull();
  });

  it("delete is hidden for a role with users, and the line says why", async () => {
    // As the server answers it: a role with users is never deletable (can_delete is false).
    form = roleAnswer({ user_count: 3, can_delete: false });
    renderPage("/admin-app/roles/5/");
    await screen.findByRole("heading", { name: "Тайлангийн бүлэг" });
    expect(screen.queryByRole("button", { name: "Устгах" })).toBeNull();
    expect(screen.getByText(IN_USE_LINE)).toBeTruthy();
  });

  it("a built-in role has no delete button and no in-use line", async () => {
    form = roleAnswer({ builtin: true, name: "Admin", label: "Үндсэн бүлэг", user_count: 2, can_delete: false });
    renderPage("/admin-app/roles/5/");
    await screen.findByRole("heading", { name: "Үндсэн бүлэг" });
    expect(screen.queryByRole("button", { name: "Устгах" })).toBeNull();
    expect(screen.queryByText(IN_USE_LINE)).toBeNull();
    expect(screen.getByText(BUILTIN_HELP)).toBeTruthy();
  });

  it("does not disable the buttons while the delete question is open", async () => {
    h.confirm.mockReturnValue(new Promise(() => {}));
    renderPage("/admin-app/roles/5/");
    fireEvent.click(await screen.findByRole("button", { name: "Устгах" }));
    await waitFor(() => expect(h.confirm).toHaveBeenCalledTimes(1));
    expect((screen.getByRole("button", { name: "Устгах" }) as HTMLButtonElement).disabled).toBe(false);
    expect((saveButton() as HTMLButtonElement).disabled).toBe(false);
    expect(h.post).not.toHaveBeenCalled();
  });

  it("shows the not-found page when the role is refused with 403", async () => {
    formStatus = 403;
    renderPage("/admin-app/roles/5/");
    await waitFor(() => expect(h.get).toHaveBeenCalled());
    expect(screen.queryByRole("heading", { name: "Тайлангийн бүлэг" })).toBeNull();
    expect(screen.queryByLabelText("Нэр *")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the house not-found page when the role does not exist", async () => {
    formStatus = 404;
    renderPage("/admin-app/roles/99/");
    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
    expect(screen.queryByLabelText("Нэр *")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the load-failed alert when the role cannot be loaded", async () => {
    formStatus = 500;
    renderPage("/admin-app/roles/5/");
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText("Мэдээлэл ачаалж чадсангүй.")).toBeTruthy();
  });

  it("deletes after the confirm question and goes back to the list", async () => {
    h.confirm.mockResolvedValue(true);
    h.post.mockImplementation(async () => ok({ ok: true }));
    renderPage("/admin-app/roles/5/");
    fireEvent.click(await screen.findByRole("button", { name: "Устгах" }));
    await waitFor(() => expect(location()).toBe("/admin-app/roles/"));
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/admin-roles/{pk}/delete");
  });

  it("navigates to the new role's page after a saved add", async () => {
    form = roleAnswer({ id: null, is_new: true, can_delete: false, permission_ids: [], name: "" });
    saveAnswer = async () => ok({ ok: true, id: 9, field_errors: {}, form_errors: [] });
    renderPage("/admin-app/roles/new/");
    fireEvent.change(await screen.findByLabelText("Нэр *"), { target: { value: "Шинэ" } });
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(location()).toBe("/admin-app/roles/9/"));
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/admin-roles");
  });

  it("after a saved add the new role's page has working save and delete", async () => {
    form = roleAnswer({ id: null, is_new: true, can_delete: false, permission_ids: [], name: "" });
    // The save stores the role: from now on the form (and the page the app opens) is role 9, which can be deleted.
    saveAnswer = async () => {
      form = roleAnswer({ id: 9, is_new: false, can_delete: true, user_count: 0, permission_ids: [], name: "Шинэ" });
      return ok({ ok: true, id: 9, field_errors: {}, form_errors: [] });
    };
    h.confirm.mockResolvedValue(true);
    h.post.mockImplementation(async (path: string) => (path.endsWith("/delete") ? ok({ ok: true }) : saveAnswer()));
    renderPage("/admin-app/roles/new/");
    fireEvent.change(await screen.findByLabelText("Нэр *"), { target: { value: "Шинэ" } });
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(location()).toBe("/admin-app/roles/9/"));
    // The same page instance now shows role 9: both buttons work without a reload.
    await waitFor(() => expect((saveButton() as HTMLButtonElement).disabled).toBe(false));
    const remove = await screen.findByRole("button", { name: "Устгах" });
    expect((remove as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(remove);
    await waitFor(() => expect(location()).toBe("/admin-app/roles/"));
    const deleteCall = h.post.mock.calls.find((call) => call[0] === "/api/v1/admin-roles/{pk}/delete");
    expect(deleteCall).toBeTruthy();
    expect(deleteCall![1]).toMatchObject({ params: { path: { pk: 9 } } });
  });

  it("asks before leaving with unsaved edits and stays when the user refuses", async () => {
    h.confirm.mockResolvedValue(false);
    renderPage("/admin-app/roles/5/");
    fireEvent.change(await screen.findByLabelText("Нэр *"), { target: { value: "Болд" } });
    fireEvent.click(screen.getByRole("link", { name: /^← / }));
    await waitFor(() => expect(h.confirm).toHaveBeenCalledTimes(1));
    expect(location()).toBe("/admin-app/roles/5/");
  });

  it("hides the save button and disables the picker of a read-only role", async () => {
    form = roleAnswer({ can_change: false, can_delete: false });
    renderPage("/admin-app/roles/5/");
    await screen.findByRole("heading", { name: "Тайлангийн бүлэг" });
    expect(saveButton()).toBeNull();
    const box = screen.getByLabelText("Харах") as HTMLInputElement;
    expect(box.disabled).toBe(true);
  });
});
