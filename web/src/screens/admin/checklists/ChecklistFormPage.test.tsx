import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import type { TemplateFormOut } from "../../../api/adminChecklists";
import { isUnsaved, setUnsaved } from "../../../lib/unsaved";
import { ChecklistFormPage } from "./ChecklistFormPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as RoleFormPage.test.tsx does).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), confirm: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));
vi.mock("../../../widgets/confirm", () => ({ confirm: (...args: unknown[]) => h.confirm(...args) }));
vi.mock("../../../api/me", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../../api/me")>()),
  retryMe: () => false,
}));

const SAVE_TEXT = "Хадгалах";
const DELETE_TEXT = "Устгах";
const DELETE_CONFIRM = "Энэ загварыг устгах уу? Эхэлсэн жагсаалтууд хэвээр үлдэнэ.";
const READ_ONLY = "Зөвхөн харах эрхтэй.";
const HINT = "Хоосон бол энэ төрлийн бүх тохиолдолд ашиглана.";
const BLANK_TITLE = "Даалгаврын нэр хоосон байж болохгүй.";
const NO_OWNER = "Даалгаварт нэг эзэн (эрхийн бүлэг эсвэл шууд удирдлага) заана.";
const PHONE_WIDTH = 375;

// A template as the server gives it: an offboarding template with one reason ticked and two rows.
function formAnswer(overrides: Partial<TemplateFormOut> = {}): TemplateFormOut {
  return {
    id: 3,
    kind: "offboarding",
    name: "Гарах жагсаалт",
    is_default: false,
    active: true,
    reasons: ["resign"],
    can_change: true,
    can_delete: true,
    kinds: [
      { value: "onboarding", label: "Ажилд орох" },
      { value: "offboarding", label: "Ажлаас гарах" },
    ],
    owner_choices: [
      { value: "manager", label: "Шууд удирдлага" },
      { value: "group:1", label: "Удирдлага" },
    ],
    reason_choices: {
      onboarding: [{ value: "new_hire", label: "Шинэ ажилтан" }],
      offboarding: [
        { value: "resign", label: "Өөрөө гарах" },
        { value: "dismissed", label: "Халагдах" },
      ],
    },
    tasks: [
      { id: 10, title: "Карт олгох", owner: "manager", due_offset_days: 0, required: true },
      { id: 11, title: "Сургалт", owner: "group:1", due_offset_days: 3, required: false },
    ],
    ...overrides,
  };
}

let form: TemplateFormOut = formAnswer();
let formStatus = 200;
let saveAnswer: () => unknown = () => ok({ ok: true, id: 3, field_errors: {}, form_errors: [] });
const posts: { path: string; pk: unknown; body: unknown }[] = [];
const scrolled: { el: Element }[] = [];
const lastScrolled = (): Element | undefined => scrolled.at(-1)?.el;

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function Probe() {
  const location = useLocation();
  return <div data-testid="loc">{location.pathname + location.search}</div>;
}

function renderPage(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/admin-app/checklist-templates/new/" element={<ChecklistFormPage />} />
          <Route path="/admin-app/checklist-templates/:pk/" element={<ChecklistFormPage />} />
          <Route path="/admin-app/checklist-templates/" element={null} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function row(index: number): HTMLElement {
  const element = document.getElementById(`task-${index}`);
  if (!element) throw new Error(`no task-${index}`);
  return element;
}

function pickOption(triggerId: string, option: string) {
  fireEvent.mouseDown(document.getElementById(triggerId) as HTMLElement);
  fireEvent.click(within(screen.getByRole("listbox")).getByRole("option", { name: option }));
}

function lastPost() {
  return posts[posts.length - 1];
}

describe("ChecklistFormPage", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
    h.confirm.mockReset();
    posts.length = 0;
    form = formAnswer();
    formStatus = 200;
    saveAnswer = () => ok({ ok: true, id: 3, field_errors: {}, form_errors: [] });
    h.get.mockImplementation(async (path: string) => {
      if (path !== "/api/v1/admin-checklists/form") return { data: undefined, error: {}, response: { ok: false, status: 404 } };
      if (formStatus !== 200) return { data: undefined, error: {}, response: { ok: false, status: formStatus } };
      return ok(form);
    });
    h.post.mockImplementation(async (path: string, options?: { params?: { path?: { pk?: unknown } }; body?: unknown }) => {
      posts.push({ path, pk: options?.params?.path?.pk, body: options?.body });
      return saveAnswer();
    });
    h.confirm.mockResolvedValue(true);
    setUnsaved("checklist-form", false);
    scrolled.length = 0;
    // jsdom has no scrollIntoView; the mock records the element the page scrolls to.
    Element.prototype.scrollIntoView = function (this: Element) {
      scrolled.push({ el: this });
    };
  });

  afterEach(() => {
    cleanup();
    document.title = "";
    setUnsaved("checklist-form", false);
  });

  it("the add page is titled, has a save button and no delete button", async () => {
    form = formAnswer({ id: null, name: "", kind: "onboarding", reasons: [], tasks: [], can_delete: false });
    renderPage("/admin-app/checklist-templates/new/");
    expect(await screen.findByRole("button", { name: SAVE_TEXT })).toBeTruthy();
    expect(screen.queryByRole("button", { name: DELETE_TEXT })).toBeNull();
    expect(h.get.mock.calls[0][1]).toEqual({ params: { query: {} } });
  });

  it("the edit page fills the header fields and the task rows from the server", async () => {
    renderPage("/admin-app/checklist-templates/3/");
    expect((await screen.findByLabelText(/^Нэр/)  as HTMLInputElement).value).toBe("Гарах жагсаалт");
    expect((within(row(0)).getByLabelText("Даалгавар") as HTMLInputElement).value).toBe("Карт олгох");
    expect((within(row(1)).getByLabelText("Хугацаа (өдөр)") as HTMLInputElement).value).toBe("3");
    expect(h.get.mock.calls[0][1]).toEqual({ params: { query: { pk: 3 } } });
  });

  it("the reason chips show only the chosen kind, and a kind change drops the other kind's ticks", async () => {
    renderPage("/admin-app/checklist-templates/3/");
    expect(await screen.findByRole("checkbox", { name: "Өөрөө гарах" })).toBeTruthy();
    expect(screen.queryByRole("checkbox", { name: "Шинэ ажилтан" })).toBeNull();
    pickOption("kind-input", "Ажилд орох");
    expect(screen.getByRole("checkbox", { name: "Шинэ ажилтан" })).toBeTruthy();
    expect(screen.queryByRole("checkbox", { name: "Өөрөө гарах" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: SAVE_TEXT }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(lastPost().body).toMatchObject({ kind: "onboarding", reasons: [] });
  });

  it("the empty hint shows while no reason is ticked", async () => {
    form = formAnswer({ reasons: [] });
    renderPage("/admin-app/checklist-templates/3/");
    expect(await screen.findByText(HINT)).toBeTruthy();
  });

  it("adding, moving and removing rows posts the rows in screen order", async () => {
    renderPage("/admin-app/checklist-templates/3/");
    await screen.findByLabelText(/^Нэр/);
    fireEvent.click(screen.getByRole("button", { name: "Даалгавар нэмэх" }));
    fireEvent.change(within(row(2)).getByLabelText("Даалгавар"), { target: { value: "Шинэ" } });
    fireEvent.click(within(row(1)).getByRole("button", { name: "Дээш" }));
    fireEvent.click(within(row(1)).getByRole("button", { name: "Хасах" }));
    fireEvent.click(screen.getByRole("button", { name: SAVE_TEXT }));
    await waitFor(() => expect(posts).toHaveLength(1));
    const tasks = (lastPost().body as { tasks: { title: string; id: number | null }[] }).tasks;
    expect(tasks.map((task) => task.title)).toEqual(["Сургалт", "Шинэ"]);
    expect(tasks.map((task) => task.id)).toEqual([11, null]);
  });

  it("a blank row title is refused on the screen with no request, and the page scrolls to that row", async () => {
    renderPage("/admin-app/checklist-templates/3/");
    await screen.findByLabelText(/^Нэр/);
    fireEvent.click(screen.getByRole("button", { name: "Даалгавар нэмэх" }));
    fireEvent.click(screen.getByRole("button", { name: SAVE_TEXT }));
    expect(await within(row(2)).findByText(BLANK_TITLE)).toBeTruthy();
    expect(row(2).getAttribute("data-error")).toBe("true");
    expect(posts).toHaveLength(0);
    expect(lastScrolled()?.id).toBe("task-2");
  });

  it("a refused save keeps the typed rows, shows the row error under its box and scrolls to it", async () => {
    saveAnswer = () =>
      ok({ ok: false, id: null, field_errors: { "tasks.1.owner": [NO_OWNER] }, form_errors: [] });
    renderPage("/admin-app/checklist-templates/3/");
    await screen.findByLabelText(/^Нэр/);
    fireEvent.change(within(row(0)).getByLabelText("Даалгавар"), { target: { value: "Карт олгох дахин" } });
    fireEvent.click(screen.getByRole("button", { name: SAVE_TEXT }));
    expect(await within(row(1)).findByText(NO_OWNER)).toBeTruthy();
    expect((within(row(0)).getByLabelText("Даалгавар") as HTMLInputElement).value).toBe("Карт олгох дахин");
    expect(lastScrolled()?.id).toBe("task-1");
  });

  it("a refused header field shows its error under the box and scrolls to the field", async () => {
    saveAnswer = () => ok({ ok: false, id: null, field_errors: { name: ["Нэр хоосон байж болохгүй."] }, form_errors: [] });
    renderPage("/admin-app/checklist-templates/3/");
    await screen.findByLabelText(/^Нэр/);
    fireEvent.click(screen.getByRole("button", { name: SAVE_TEXT }));
    expect(await screen.findByText("Нэр хоосон байж болохгүй.")).toBeTruthy();
    expect(lastScrolled()?.id).toBe("name");
  });

  it("a refused save with a form error shows it at the top of the form", async () => {
    saveAnswer = () =>
      ok({ ok: false, id: null, field_errors: {}, form_errors: ["Энэ төрөлд үндсэн загвар аль хэдийн байна."] });
    renderPage("/admin-app/checklist-templates/3/");
    await screen.findByLabelText(/^Нэр/);
    fireEvent.click(screen.getByRole("button", { name: SAVE_TEXT }));
    expect((await screen.findByRole("alert")).textContent).toContain("Энэ төрөлд үндсэн загвар аль хэдийн байна.");
  });

  it("a read-only template shows the note, no save button, and every box disabled", async () => {
    form = formAnswer({ can_change: false, can_delete: false });
    renderPage("/admin-app/checklist-templates/3/");
    expect(await screen.findByText(READ_ONLY)).toBeTruthy();
    expect(screen.queryByRole("button", { name: SAVE_TEXT })).toBeNull();
    expect(screen.queryByRole("button", { name: "Даалгавар нэмэх" })).toBeNull();
    expect((screen.getByLabelText(/^Нэр/) as HTMLInputElement).disabled).toBe(true);
  });

  it("delete asks first and posts only when the user confirms, then goes to the list", async () => {
    renderPage("/admin-app/checklist-templates/3/");
    fireEvent.click(await screen.findByRole("button", { name: DELETE_TEXT }));
    expect(h.confirm).toHaveBeenCalledWith(DELETE_CONFIRM);
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(lastPost()).toMatchObject({ path: "/api/v1/admin-checklists/{pk}/delete", pk: 3 });
    expect(screen.getByTestId("loc").textContent).toBe("/admin-app/checklist-templates/");
  });

  it("delete does nothing when the user cancels", async () => {
    h.confirm.mockResolvedValue(false);
    renderPage("/admin-app/checklist-templates/3/");
    fireEvent.click(await screen.findByRole("button", { name: DELETE_TEXT }));
    await waitFor(() => expect(h.confirm).toHaveBeenCalled());
    expect(posts).toHaveLength(0);
  });

  it("a read-only template offers no delete button even when can_delete is true", async () => {
    form = formAnswer({ can_change: false, can_delete: true });
    renderPage("/admin-app/checklist-templates/3/");
    await screen.findByText(READ_ONLY);
    expect(screen.queryByRole("button", { name: DELETE_TEXT })).toBeNull();
  });

  it("a typed letter over an invalid-as-number offset still marks the page unsaved", async () => {
    renderPage("/admin-app/checklist-templates/3/");
    await screen.findByLabelText(/^Нэр/);
    const offset = within(row(0)).getByLabelText("Хугацаа (өдөр)") as HTMLInputElement;
    expect(offset.value).toBe("0");
    fireEvent.change(offset, { target: { value: "x" } });
    expect(isUnsaved("checklist-form")).toBe(true);
  });

  it("Save is disabled while the delete confirm dialog is open, and enabled again after it closes", async () => {
    let answer: (value: boolean) => void = () => {};
    h.confirm.mockReturnValue(new Promise<boolean>((resolve) => (answer = resolve)));
    renderPage("/admin-app/checklist-templates/3/");
    fireEvent.click(await screen.findByRole("button", { name: DELETE_TEXT }));
    await waitFor(() => expect((screen.getByRole("button", { name: SAVE_TEXT }) as HTMLButtonElement).disabled).toBe(true));
    answer(false);
    await waitFor(() => expect((screen.getByRole("button", { name: SAVE_TEXT }) as HTMLButtonElement).disabled).toBe(false));
  });

  it("no delete button when the user may not delete", async () => {
    form = formAnswer({ can_delete: false });
    renderPage("/admin-app/checklist-templates/3/");
    await screen.findByLabelText(/^Нэр/);
    expect(screen.queryByRole("button", { name: DELETE_TEXT })).toBeNull();
  });

  it("a save of a new template goes to that template's page", async () => {
    form = formAnswer({ id: null, name: "", kind: "onboarding", reasons: [], tasks: [], can_delete: false });
    saveAnswer = () => ok({ ok: true, id: 12, field_errors: {}, form_errors: [] });
    renderPage("/admin-app/checklist-templates/new/");
    fireEvent.change(await screen.findByLabelText(/^Нэр/), { target: { value: "Шинэ жагсаалт" } });
    fireEvent.click(screen.getByRole("button", { name: SAVE_TEXT }));
    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/checklist-templates/12/"));
    expect(lastPost()).toMatchObject({ path: "/api/v1/admin-checklists" });
  });

  it("a typed change marks the page unsaved", async () => {
    renderPage("/admin-app/checklist-templates/3/");
    fireEvent.change(await screen.findByLabelText(/^Нэр/), { target: { value: "Өөр нэр" } });
    expect(isUnsaved("checklist-form")).toBe(true);
  });

  it("a user without the right to view gets the house 403 page", async () => {
    formStatus = 403;
    renderPage("/admin-app/checklist-templates/3/");
    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
  });

  it("an unknown template gets the house 404 page", async () => {
    formStatus = 404;
    renderPage("/admin-app/checklist-templates/99/");
    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
  });

  it("at 375 px every button is at least 44 px high and no box is a fixed width over 375", async () => {
    window.innerWidth = PHONE_WIDTH;
    const { container } = renderPage("/admin-app/checklist-templates/3/");
    await screen.findByLabelText(/^Нэр/);
    for (const button of container.querySelectorAll("button")) {
      expect(button.className).toContain("min-h-11");
    }
    for (const box of container.querySelectorAll<HTMLElement>("[style]")) {
      const width = parseFloat(box.style.width);
      if (!Number.isNaN(width)) expect(width).toBeLessThanOrEqual(PHONE_WIDTH);
    }
  });
});
