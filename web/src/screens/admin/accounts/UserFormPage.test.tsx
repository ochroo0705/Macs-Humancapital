import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import type { UserFormOut } from "../../../api/adminAccounts";
import { formatDateTime } from "../../../lib/formatDate";
import { setUnsaved } from "../../../lib/unsaved";
import { UserFormPage } from "./UserFormPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as in RoleFormPage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), confirm: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));
vi.mock("../../../widgets/confirm", () => ({ confirm: (...args: unknown[]) => h.confirm(...args) }));

// Every navigate call is recorded with its arguments and whether the one-time password is still on screen then.
const nav = vi.hoisted(() => ({
  calls: [] as { args: unknown[]; passwordOnScreen: boolean }[],
  password: "",
}));
vi.mock("react-router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router")>();
  return {
    ...actual,
    useNavigate: () => {
      const real = actual.useNavigate();
      return (...args: unknown[]) => {
        nav.calls.push({
          args,
          passwordOnScreen: nav.password !== "" && document.body.textContent?.includes(nav.password) === true,
        });
        return (real as (...a: unknown[]) => void)(...args);
      };
    },
  };
});

// The hook retries a 500 with back-off (retryMe). The tests answer at once: no retry here.
vi.mock("../../../api/me", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../../api/me")>()),
  retryMe: () => false,
}));

const INFO_TAB = "Хувийн мэдээлэл";
const RIGHTS_TAB = "Эрхүүд";
const FLAGS_NOTE = "Сүүлийн супер админ тул унтраах боломжгүй. Эхлээд өөр супер админ нэмнэ үү.";
const DELETE_TEXT = "Энэ хэрэглэгчийг устгах уу?";
const ALL_RIGHTS_TEXT = "Бүх эрхтэй";
const SAVED_NOTE = "Хадгалагдлаа";

// A user form as the server gives it; a test changes only what it needs. The HR role gives permission 1.
function userAnswer(overrides: Partial<UserFormOut> = {}): UserFormOut {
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
    permission_ids: [2],
    roles: [{ id: 3, name: "hr", label: "Хүний нөөц", permission_ids: [1] }],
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
    branches: [{ id: 1, name: "Төв салбар" }],
    departments: [{ id: 2, name: "Санхүү" }],
    scope: { limited: false, branch_ids: [], department_ids: [], include_sub_departments: false, own_team: false },
    ...overrides,
  };
}

let form: UserFormOut = userAnswer();
// What the stubbed form GET answers: a body, or a refusal status (403, 404, 500).
let formStatus = 200;
// What the stubbed POST answers; a test replaces it.
let saveAnswer: () => Promise<unknown> = async () => ok({ ok: true, id: 5, temp_password: null, field_errors: {}, form_errors: [] });
// What the stubbed reset POST (/api/v1/admin-users/{pk}/password) answers; a test replaces it.
let resetAnswer: () => Promise<unknown> = async () => ok({ ok: true, temp_password: RESET_PASSWORD, username: "bat" });
const ADD_PASSWORD = "Xk7-Pq2-Lm9";
const RESET_PASSWORD = "Rt4-Vn8-Yz1";
const RESET_PATH = "/api/v1/admin-users/{pk}/password";
const RESET_BUTTON = "Түр нууц үг үүсгэх";
const RESET_CONFIRM = "Шинэ түр нууц үг үүсгэх үү? Одоогийн нууц үг ажиллахаа больж, хэрэглэгч анх нэвтрэхдээ солих шаардлагатай болно.";
const SAVE_FAILED = "Мэдээллийг хадгалж чадсангүй.";
const DONE_BUTTON = "Болсон";

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

// Shows the router's address and its state, so a test can read where the page went and whether it passed a state.
function Probe() {
  const location = useLocation();
  return (
    <>
      <div data-testid="loc">{location.pathname}</div>
      <div data-testid="state">{JSON.stringify(location.state)}</div>
    </>
  );
}

// Every text the browser keeps between visits, as one string: local and session storage keys and values.
function storedText(): string {
  const parts: string[] = [];
  for (const store of [localStorage, sessionStorage]) {
    for (let i = 0; i < store.length; i++) {
      const key = store.key(i) ?? "";
      parts.push(`${key}=${store.getItem(key) ?? ""}`);
    }
  }
  return parts.join("\n");
}

function renderPage(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/admin-app/users/new/" element={<UserFormPage />} />
          <Route path="/admin-app/users/:pk/" element={<UserFormPage />} />
          <Route path="/admin-app/users/" element={<div>list</div>} />
          <Route path="/admin-app/" element={<div>home</div>} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...view, client };
}

// True while some mutation in the query client still holds a result that contains the given text.
function resultHeld(client: QueryClient, text: string): boolean {
  return client
    .getMutationCache()
    .getAll()
    .some((m) => JSON.stringify(m.state.data ?? null).includes(text));
}

function location(): string {
  return screen.getByTestId("loc").textContent ?? "";
}

function saveButton() {
  return screen.queryByRole("button", { name: "Хадгалах" });
}

// A tab by its visible name; a tab with an error also has «алдаа бий» in its name, so the match is by prefix.
function tab(name: string): HTMLElement {
  return screen.getByRole("tab", { name: new RegExp(`^${name}`) });
}

// The body of the last POST to the user save path (add or edit), as the stub received it.
function savedBody(): Record<string, unknown> {
  const call = h.post.mock.calls.find((c) => String(c[0]).startsWith("/api/v1/admin-users"));
  expect(call).toBeTruthy();
  return (call![1] as { body: Record<string, unknown> }).body;
}

describe("UserFormPage", () => {
  beforeEach(() => {
    form = userAnswer();
    formStatus = 200;
    saveAnswer = async () => ok({ ok: true, id: 5, temp_password: null, field_errors: {}, form_errors: [] });
    nav.calls = [];
    nav.password = "";
    h.get.mockReset();
    h.post.mockReset();
    h.confirm.mockReset();
    h.get.mockImplementation(async (path: string) => {
      if (path !== "/api/v1/admin-users/form") return { data: undefined, error: {}, response: { ok: false, status: 404 } };
      if (formStatus !== 200) {
        return { data: undefined, error: {}, response: { ok: false, status: formStatus } };
      }
      return ok(form);
    });
    h.post.mockImplementation(async (path: string) => (path === RESET_PATH ? resetAnswer() : saveAnswer()));
    resetAnswer = async () => ok({ ok: true, temp_password: RESET_PASSWORD, username: "bat" });
  });

  afterEach(() => {
    cleanup();
    setUnsaved("user-form", false);
    document.title = "";
  });

  it("draws the title, the username box and the personal tab first", async () => {
    renderPage("/admin-app/users/5/");
    expect(await screen.findByRole("heading", { name: "Бат Болд" })).toBeTruthy();
    expect((screen.getByLabelText("Нэвтрэх нэр *") as HTMLInputElement).value).toBe("bat");
    expect(tab(INFO_TAB).getAttribute("aria-selected")).toBe("true");
    expect(tab(RIGHTS_TAB).getAttribute("aria-selected")).toBe("false");
  });

  it("shows the last login and the joined date on an edit, and not on the add form", async () => {
    renderPage("/admin-app/users/5/");
    expect(await screen.findByText(formatDateTime(form.last_login))).toBeTruthy();
    expect(screen.getByText(formatDateTime(form.date_joined))).toBeTruthy();
    cleanup();
    form = userAnswer({ id: null, is_new: true, username: "", first_name: "", last_name: "", email: "", permission_ids: [], group_ids: [], can_delete: false, last_login: "", date_joined: "" });
    renderPage("/admin-app/users/new/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    expect(screen.queryByText("Сүүлд нэвтэрсэн")).toBeNull();
  });

  it("switches tabs by click and by the arrow, Home and End keys", async () => {
    renderPage("/admin-app/users/5/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    fireEvent.click(tab(RIGHTS_TAB));
    expect(screen.getByRole("switch", { name: "Идэвхтэй" })).toBeTruthy();
    expect(screen.queryByLabelText("Нэвтрэх нэр *")).toBeNull();
    fireEvent.keyDown(tab(RIGHTS_TAB), { key: "ArrowLeft" });
    expect(screen.getByLabelText("Нэвтрэх нэр *")).toBeTruthy();
    fireEvent.keyDown(tab(INFO_TAB), { key: "End" });
    expect(screen.getByRole("switch", { name: "Идэвхтэй" })).toBeTruthy();
    fireEvent.keyDown(tab(RIGHTS_TAB), { key: "Home" });
    expect(screen.getByLabelText("Нэвтрэх нэр *")).toBeTruthy();
  });

  it("shows the note under the switches and disables all three when the flags are locked", async () => {
    form = userAnswer({ flags_locked: true, flags_note: FLAGS_NOTE });
    renderPage("/admin-app/users/5/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    fireEvent.click(tab(RIGHTS_TAB));
    expect(screen.getByText(FLAGS_NOTE)).toBeTruthy();
    for (const name of ["Идэвхтэй", "Удирдлагын хэсэгт нэвтрэх", "Бүх эрхтэй (супер админ)"]) {
      expect((screen.getByRole("switch", { name }) as HTMLInputElement).disabled).toBe(true);
    }
  });

  it("disables the superuser switch when the user may not set superuser", async () => {
    form = userAnswer({ can_set_superuser: false });
    renderPage("/admin-app/users/5/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    fireEvent.click(tab(RIGHTS_TAB));
    expect((screen.getByRole("switch", { name: "Бүх эрхтэй (супер админ)" }) as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByRole("switch", { name: "Идэвхтэй" }) as HTMLInputElement).disabled).toBe(false);
  });

  it("ticking the HR role greys the permissions it gives and the saved body has only the direct ids", async () => {
    renderPage("/admin-app/users/5/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    fireEvent.click(tab(RIGHTS_TAB));
    fireEvent.click(screen.getByLabelText("Хүний нөөц"));
    const given = screen.getByLabelText("Харах") as HTMLInputElement;
    expect(given.checked).toBe(true);
    expect(given.disabled).toBe(true);
    expect(screen.getByTitle("Хүний нөөц бүлгээс")).toBeTruthy();
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(savedBody()).toMatchObject({ group_ids: [3], permission_ids: [2] });
  });

  it("keeps a direct tick of a permission a role also gives (Review Focus 5)", async () => {
    form = userAnswer({ group_ids: [3], permission_ids: [1] });
    renderPage("/admin-app/users/5/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    fireEvent.click(tab(RIGHTS_TAB));
    expect(screen.getByLabelText(/^Харах/)).toBeTruthy();
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(savedBody()).toMatchObject({ group_ids: [3], permission_ids: [1] });
  });

  it("shows the all-permissions line instead of the picker for a superuser", async () => {
    form = userAnswer({ is_superuser: true });
    renderPage("/admin-app/users/5/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    fireEvent.click(tab(RIGHTS_TAB));
    expect(screen.getByText("Бүх эрхтэй")).toBeTruthy();
    expect(screen.queryByLabelText("Харах")).toBeNull();
  });

  it("hides the scope lists until the limit is on, and sends the ticked branch id", async () => {
    renderPage("/admin-app/users/5/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    expect(screen.queryByLabelText("Төв салбар")).toBeNull();
    fireEvent.click(screen.getByRole("switch", { name: "Хязгаарлах" }));
    fireEvent.click(screen.getByLabelText("Төв салбар"));
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(savedBody()).toMatchObject({
      scope: { limited: true, branch_ids: [1], department_ids: [], include_sub_departments: false, own_team: false },
    });
  });

  it("puts a field error under the username box, a dot on the personal tab, and jumps back to it", async () => {
    saveAnswer = async () =>
      ok({ ok: false, id: null, temp_password: null, field_errors: { username: ["Нэр давтагдсан байна."] }, form_errors: [] });
    renderPage("/admin-app/users/5/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    fireEvent.click(tab(RIGHTS_TAB));
    fireEvent.click(saveButton()!);
    expect(await screen.findByText("Нэр давтагдсан байна.")).toBeTruthy();
    expect(tab(INFO_TAB).getAttribute("aria-selected")).toBe("true");
    expect(within(tab(INFO_TAB)).getByTestId("tab-error")).toBeTruthy();
    expect(within(tab(RIGHTS_TAB)).queryByTestId("tab-error")).toBeNull();
    expect((screen.getByLabelText("Нэвтрэх нэр *") as HTMLInputElement).getAttribute("aria-invalid")).toBe("true");
  });

  it("jumps to the rights tab when permission_ids has the error", async () => {
    saveAnswer = async () =>
      ok({ ok: false, id: null, temp_password: null, field_errors: { permission_ids: ["Эрх буруу байна."] }, form_errors: [] });
    renderPage("/admin-app/users/5/");
    fireEvent.click(await screen.findByRole("button", { name: "Хадгалах" }));
    expect(await screen.findByText("Эрх буруу байна.")).toBeTruthy();
    expect(tab(RIGHTS_TAB).getAttribute("aria-selected")).toBe("true");
    expect(within(tab(RIGHTS_TAB)).getByTestId("tab-error")).toBeTruthy();
  });

  it("shows a permission_ids error while is_superuser is on, on the rights tab", async () => {
    form = userAnswer({ is_superuser: true });
    saveAnswer = async () =>
      ok({ ok: false, id: null, temp_password: null, field_errors: { permission_ids: ["Эрх буруу байна."] }, form_errors: [] });
    renderPage("/admin-app/users/5/");
    fireEvent.click(await screen.findByRole("button", { name: "Хадгалах" }));
    expect(await screen.findByText("Эрх буруу байна.")).toBeTruthy();
    expect(tab(RIGHTS_TAB).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByText(ALL_RIGHTS_TEXT)).toBeTruthy();
  });

  it("keeps the direct permission ids unchanged when a super admin is saved", async () => {
    form = userAnswer({ is_superuser: true, permission_ids: [2] });
    renderPage("/admin-app/users/5/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(savedBody()).toMatchObject({ is_superuser: true, permission_ids: [2] });
  });

  it("gives the error tab a text the screen reader can read", async () => {
    saveAnswer = async () =>
      ok({ ok: false, id: null, temp_password: null, field_errors: { username: ["Буруу."] }, form_errors: [] });
    renderPage("/admin-app/users/5/");
    fireEvent.click(await screen.findByRole("button", { name: "Хадгалах" }));
    await screen.findByText("Буруу.");
    expect(tab(INFO_TAB).textContent).toContain("алдаа бий");
    expect(tab(RIGHTS_TAB).textContent).not.toContain("алдаа бий");
  });

  it("keeps the typed values after a refused save", async () => {
    saveAnswer = async () =>
      ok({ ok: false, id: null, temp_password: null, field_errors: { username: ["Буруу."] }, form_errors: ["Хадгалж чадсангүй."] });
    renderPage("/admin-app/users/5/");
    fireEvent.change(await screen.findByLabelText("Нэвтрэх нэр *"), { target: { value: "bold2" } });
    fireEvent.click(saveButton()!);
    expect(await screen.findByText("Хадгалж чадсангүй.")).toBeTruthy();
    expect((screen.getByLabelText("Нэвтрэх нэр *") as HTMLInputElement).value).toBe("bold2");
  });

  it("sends nothing on a second submit while the save is pending", async () => {
    let finish: (value: unknown) => void = () => {};
    saveAnswer = () => new Promise((resolve) => (finish = resolve));
    renderPage("/admin-app/users/5/");
    fireEvent.change(await screen.findByLabelText("Нэр"), { target: { value: "Болд" } });
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    // The button is disabled now; a submit of the form reaches the handler, and only the in-flight ref stops it.
    fireEvent.submit(saveButton()!.closest("form")!);
    finish(ok({ ok: true, id: 5, temp_password: null, field_errors: {}, form_errors: [] }));
    expect(await screen.findByText(SAVED_NOTE)).toBeTruthy();
    expect(h.post).toHaveBeenCalledTimes(1);
  });

  it("stays on the page after a saved edit", async () => {
    renderPage("/admin-app/users/5/");
    fireEvent.change(await screen.findByLabelText("Нэр"), { target: { value: "Болд" } });
    fireEvent.click(saveButton()!);
    expect(await screen.findByText(SAVED_NOTE)).toBeTruthy();
    expect(location()).toBe("/admin-app/users/5/");
  });

  it("shows the temporary password panel after a saved add and does not navigate yet", async () => {
    form = userAnswer({ id: null, is_new: true, can_delete: false, username: "", first_name: "", last_name: "", email: "", permission_ids: [], last_login: "", date_joined: "" });
    saveAnswer = async () => ok({ ok: true, id: 9, temp_password: ADD_PASSWORD, field_errors: {}, form_errors: [] });
    renderPage("/admin-app/users/new/");
    fireEvent.change(await screen.findByLabelText("Нэвтрэх нэр *"), { target: { value: "shine" } });
    fireEvent.click(saveButton()!);
    expect(await screen.findByText(ADD_PASSWORD)).toBeTruthy();
    expect(screen.getByText("shine")).toBeTruthy();
    expect(location()).toBe("/admin-app/users/new/");
    // The page offers no second add while the panel is open.
    expect(saveButton()).toBeNull();
  });

  it("clears the password from the DOM before the navigation, and passes the router one argument only", async () => {
    form = userAnswer({ id: null, is_new: true, can_delete: false, username: "", first_name: "", last_name: "", email: "", permission_ids: [], last_login: "", date_joined: "" });
    saveAnswer = async () => ok({ ok: true, id: 9, temp_password: ADD_PASSWORD, field_errors: {}, form_errors: [] });
    nav.password = ADD_PASSWORD;
    renderPage("/admin-app/users/new/");
    fireEvent.change(await screen.findByLabelText("Нэвтрэх нэр *"), { target: { value: "shine" } });
    fireEvent.click(saveButton()!);
    fireEvent.click(await screen.findByRole("button", { name: DONE_BUTTON }));
    await waitFor(() => expect(location()).toBe("/admin-app/users/9/"));
    // The navigate call came after the password had left the DOM, and it had no state argument.
    const toNewUser = nav.calls.filter((c) => c.args[0] === "/admin-app/users/9/");
    expect(toNewUser).toHaveLength(1);
    expect(toNewUser[0].passwordOnScreen).toBe(false);
    expect(toNewUser[0].args).toEqual(["/admin-app/users/9/"]);
    expect(screen.queryByText(ADD_PASSWORD)).toBeNull();
    expect(screen.getByTestId("state").textContent).toBe("null");
  });

  it("drops the add's mutation result after the panel is done, so no mutation in the cache holds the password", async () => {
    form = userAnswer({ id: null, is_new: true, can_delete: false, username: "", first_name: "", last_name: "", email: "", permission_ids: [], last_login: "", date_joined: "" });
    saveAnswer = async () => ok({ ok: true, id: 9, temp_password: ADD_PASSWORD, field_errors: {}, form_errors: [] });
    const { client } = renderPage("/admin-app/users/new/");
    fireEvent.change(await screen.findByLabelText("Нэвтрэх нэр *"), { target: { value: "shine" } });
    fireEvent.click(saveButton()!);
    await screen.findByText(ADD_PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: DONE_BUTTON }));
    await waitFor(() => expect(resultHeld(client, ADD_PASSWORD)).toBe(false));
  });

  it("drops the reset's mutation result after the panel is done, and the page stays", async () => {
    h.confirm.mockResolvedValue(true);
    const { client } = renderPage("/admin-app/users/5/");
    fireEvent.click(await screen.findByRole("button", { name: RESET_BUTTON }));
    await screen.findByText(RESET_PASSWORD);
    expect(resultHeld(client, RESET_PASSWORD)).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: DONE_BUTTON }));
    await waitFor(() => expect(resultHeld(client, RESET_PASSWORD)).toBe(false));
    expect(location()).toBe("/admin-app/users/5/");
  });

  it("does not ask the unsaved question on the way out after a saved add", async () => {
    form = userAnswer({ id: null, is_new: true, can_delete: false, username: "", first_name: "", last_name: "", email: "", permission_ids: [], last_login: "", date_joined: "" });
    saveAnswer = async () => ok({ ok: true, id: 9, temp_password: ADD_PASSWORD, field_errors: {}, form_errors: [] });
    renderPage("/admin-app/users/new/");
    fireEvent.change(await screen.findByLabelText("Нэвтрэх нэр *"), { target: { value: "shine" } });
    fireEvent.click(saveButton()!);
    fireEvent.click(await screen.findByRole("button", { name: DONE_BUTTON }));
    await waitFor(() => expect(location()).toBe("/admin-app/users/9/"));
    expect(h.confirm).not.toHaveBeenCalled();
  });

  it("does not send a save while the reset question is open", async () => {
    // The question stays open until the test answers it, so a save clicked meanwhile must send nothing.
    let answer: (value: boolean) => void = () => {};
    h.confirm.mockImplementation(() => new Promise<boolean>((resolve) => (answer = resolve)));
    renderPage("/admin-app/users/5/");
    fireEvent.click(await screen.findByRole("button", { name: RESET_BUTTON }));
    await waitFor(() => expect(h.confirm).toHaveBeenCalledTimes(1));
    fireEvent.submit(saveButton()!.closest("form")!);
    // A mutation starts its request a tick later, so wait one macrotask before counting.
    await new Promise((resolve) => setTimeout(resolve, 10));
    const saves = h.post.mock.calls.filter((c) => c[0] !== RESET_PATH);
    expect(saves).toHaveLength(0);
    answer(false);
  });

  it("keeps the temporary password out of storage, the title, the URL and the router", async () => {
    form = userAnswer({ id: null, is_new: true, can_delete: false, username: "", first_name: "", last_name: "", email: "", permission_ids: [], last_login: "", date_joined: "" });
    saveAnswer = async () => ok({ ok: true, id: 9, temp_password: ADD_PASSWORD, field_errors: {}, form_errors: [] });
    renderPage("/admin-app/users/new/");
    fireEvent.change(await screen.findByLabelText("Нэвтрэх нэр *"), { target: { value: "shine" } });
    fireEvent.click(saveButton()!);
    await screen.findByText(ADD_PASSWORD);
    expect(storedText()).not.toContain(ADD_PASSWORD);
    expect(document.title).not.toContain(ADD_PASSWORD);
    expect(window.location.href).not.toContain(ADD_PASSWORD);
    expect(screen.getByTestId("state").textContent).not.toContain(ADD_PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: DONE_BUTTON }));
    await waitFor(() => expect(location()).toBe("/admin-app/users/9/"));
    expect(storedText()).not.toContain(ADD_PASSWORD);
    expect(document.title).not.toContain(ADD_PASSWORD);
  });

  it("navigates straight to the new user's page after a saved add that has no temporary password", async () => {
    form = userAnswer({ id: null, is_new: true, can_delete: false, username: "", first_name: "", last_name: "", email: "", permission_ids: [], last_login: "", date_joined: "" });
    saveAnswer = async () => ok({ ok: true, id: 9, temp_password: null, field_errors: {}, form_errors: [] });
    renderPage("/admin-app/users/new/");
    fireEvent.change(await screen.findByLabelText("Нэвтрэх нэр *"), { target: { value: "shine" } });
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(location()).toBe("/admin-app/users/9/"));
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/admin-users");
  });

  // The same instance sees the route change /new/ -> /:pk/ (a real MemoryRouter, no mocked navigate): after a saved add
  // the saved user's page must be fully usable, not stuck in the add form's pending state.
  it("keeps Save enabled on the saved user's page after a saved add with no temporary password", async () => {
    form = userAnswer({ id: null, is_new: true, can_delete: false, username: "", first_name: "", last_name: "", email: "", permission_ids: [], last_login: "", date_joined: "" });
    saveAnswer = async () => {
      form = userAnswer({ id: 9, is_new: false, username: "shine", can_delete: true });
      return ok({ ok: true, id: 9, temp_password: null, field_errors: {}, form_errors: [] });
    };
    renderPage("/admin-app/users/new/");
    fireEvent.change(await screen.findByLabelText("Нэвтрэх нэр *"), { target: { value: "shine" } });
    fireEvent.click(saveButton()!);
    await waitFor(() => expect(location()).toBe("/admin-app/users/9/"));
    await waitFor(() => expect((screen.getByLabelText("Нэвтрэх нэр *") as HTMLInputElement).value).toBe("shine"));
    expect((saveButton() as HTMLButtonElement).disabled).toBe(false);
    expect((screen.getByRole("button", { name: "Устгах" }) as HTMLButtonElement).disabled).toBe(false);
    expect((screen.getByRole("button", { name: RESET_BUTTON }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("keeps Save enabled on the saved user's page after the temporary password panel is done", async () => {
    form = userAnswer({ id: null, is_new: true, can_delete: false, username: "", first_name: "", last_name: "", email: "", permission_ids: [], last_login: "", date_joined: "" });
    saveAnswer = async () => {
      form = userAnswer({ id: 9, is_new: false, username: "shine", can_delete: true });
      return ok({ ok: true, id: 9, temp_password: ADD_PASSWORD, field_errors: {}, form_errors: [] });
    };
    renderPage("/admin-app/users/new/");
    fireEvent.change(await screen.findByLabelText("Нэвтрэх нэр *"), { target: { value: "shine" } });
    fireEvent.click(saveButton()!);
    expect(await screen.findByText(ADD_PASSWORD)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: DONE_BUTTON }));
    await waitFor(() => expect(location()).toBe("/admin-app/users/9/"));
    await waitFor(() => expect((screen.getByLabelText("Нэвтрэх нэр *") as HTMLInputElement).value).toBe("shine"));
    expect((saveButton() as HTMLButtonElement).disabled).toBe(false);
    expect((screen.getByRole("button", { name: "Устгах" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("hides the temporary password button on the add page", async () => {
    form = userAnswer({ id: null, is_new: true, can_delete: false, username: "", first_name: "", last_name: "", email: "", permission_ids: [], last_login: "", date_joined: "" });
    renderPage("/admin-app/users/new/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    expect(screen.queryByRole("button", { name: RESET_BUTTON })).toBeNull();
  });

  it("hides the temporary password button when the user may not be changed", async () => {
    form = userAnswer({ can_change: false, can_delete: false });
    renderPage("/admin-app/users/5/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    expect(screen.queryByRole("button", { name: RESET_BUTTON })).toBeNull();
  });

  it("creates a new temporary password after the confirm and shows it in the panel", async () => {
    h.confirm.mockResolvedValue(true);
    renderPage("/admin-app/users/5/");
    fireEvent.click(await screen.findByRole("button", { name: RESET_BUTTON }));
    expect(await screen.findByText(RESET_PASSWORD)).toBeTruthy();
    expect(h.confirm).toHaveBeenCalledWith(RESET_CONFIRM);
    expect(h.post.mock.calls.filter((c) => c[0] === RESET_PATH)).toHaveLength(1);
    expect(location()).toBe("/admin-app/users/5/");
  });

  it("sends one reset request even when the button is clicked twice", async () => {
    h.confirm.mockResolvedValue(true);
    renderPage("/admin-app/users/5/");
    const button = await screen.findByRole("button", { name: RESET_BUTTON });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(await screen.findByText(RESET_PASSWORD)).toBeTruthy();
    expect(h.confirm).toHaveBeenCalledTimes(1);
    expect(h.post.mock.calls.filter((c) => c[0] === RESET_PATH)).toHaveLength(1);
  });

  it("clears the reset password when the panel is done and stays on the page", async () => {
    h.confirm.mockResolvedValue(true);
    renderPage("/admin-app/users/5/");
    fireEvent.click(await screen.findByRole("button", { name: RESET_BUTTON }));
    await screen.findByText(RESET_PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: DONE_BUTTON }));
    expect(screen.queryByText(RESET_PASSWORD)).toBeNull();
    expect(storedText()).not.toContain(RESET_PASSWORD);
    expect(location()).toBe("/admin-app/users/5/");
    expect(screen.getByRole("button", { name: RESET_BUTTON })).toBeTruthy();
  });

  it("shows the failure line and no panel when the reset is refused with a plain JSON 403", async () => {
    h.confirm.mockResolvedValue(true);
    // A JSON 403 without the csrf code is a plain refusal: the page must not take the CSRF retry path.
    resetAnswer = async () => ({
      data: undefined,
      error: { form_errors: ["Хандах эрх байхгүй."] },
      response: new Response("{}", { status: 403, headers: { "content-type": "application/json" } }),
    });
    renderPage("/admin-app/users/5/");
    fireEvent.click(await screen.findByRole("button", { name: RESET_BUTTON }));
    expect(await screen.findByText(SAVE_FAILED)).toBeTruthy();
    expect(screen.queryByText(RESET_PASSWORD)).toBeNull();
    expect(screen.queryByRole("button", { name: DONE_BUTTON })).toBeNull();
    expect(h.post.mock.calls.filter((c) => c[0] === RESET_PATH)).toHaveLength(1);
  });

  it("sends nothing when the reset confirm is cancelled", async () => {
    h.confirm.mockResolvedValue(false);
    renderPage("/admin-app/users/5/");
    fireEvent.click(await screen.findByRole("button", { name: RESET_BUTTON }));
    await waitFor(() => expect(h.confirm).toHaveBeenCalledTimes(1));
    expect(h.post.mock.calls.filter((c) => c[0] === RESET_PATH)).toHaveLength(0);
    expect(screen.queryByRole("button", { name: DONE_BUTTON })).toBeNull();
  });

  it("hides the delete button when the user may not be deleted", async () => {
    form = userAnswer({ can_delete: false });
    renderPage("/admin-app/users/5/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    expect(screen.queryByRole("button", { name: "Устгах" })).toBeNull();
  });

  it("deletes after the confirm question and goes back to the list", async () => {
    h.confirm.mockResolvedValue(true);
    h.post.mockImplementation(async () => ok({ ok: true }));
    renderPage("/admin-app/users/5/");
    fireEvent.click(await screen.findByRole("button", { name: "Устгах" }));
    await waitFor(() => expect(location()).toBe("/admin-app/users/"));
    expect(h.confirm).toHaveBeenCalledWith(DELETE_TEXT);
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/admin-users/{pk}/delete");
  });

  it("asks before leaving with unsaved edits and stays when the user refuses", async () => {
    h.confirm.mockResolvedValue(false);
    renderPage("/admin-app/users/5/");
    fireEvent.change(await screen.findByLabelText("Нэр"), { target: { value: "Болд" } });
    fireEvent.click(screen.getByRole("link", { name: /^← / }));
    await waitFor(() => expect(h.confirm).toHaveBeenCalledTimes(1));
    expect(location()).toBe("/admin-app/users/5/");
  });

  it("hides the save button and disables the controls of a read-only user", async () => {
    form = userAnswer({ can_change: false, can_delete: false });
    renderPage("/admin-app/users/5/");
    await screen.findByLabelText("Нэвтрэх нэр *");
    expect(saveButton()).toBeNull();
    expect((screen.getByLabelText("Нэвтрэх нэр *") as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(tab(RIGHTS_TAB));
    expect((screen.getByRole("switch", { name: "Идэвхтэй" }) as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByLabelText("Хүний нөөц") as HTMLInputElement).disabled).toBe(true);
  });

  it("shows the forbidden page once the 403 answer has settled", async () => {
    formStatus = 403;
    renderPage("/admin-app/users/5/");
    // Waits for the 403 page itself: the query has settled, and only the 403 branch renders this title.
    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
    expect(h.get).toHaveBeenCalled();
    expect(screen.queryByLabelText("Нэвтрэх нэр *")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the house not-found page when the user does not exist", async () => {
    formStatus = 404;
    renderPage("/admin-app/users/99/");
    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
    expect(screen.queryByLabelText("Нэвтрэх нэр *")).toBeNull();
  });

  it("shows the load-failed alert when the user cannot be loaded", async () => {
    formStatus = 500;
    renderPage("/admin-app/users/5/");
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText("Мэдээлэл ачаалж чадсангүй.")).toBeTruthy();
  });
});
