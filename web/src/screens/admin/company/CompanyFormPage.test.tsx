import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router";
import type { CompanyField, CompanyFormOut } from "../../../api/adminCompany";
import { isUnsaved, setUnsaved } from "../../../lib/unsaved";
import { CompanyFormPage } from "./CompanyFormPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as in UserFormPage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

// The hook retries a 500 with back-off (retryMe). The tests answer at once: no retry here.
vi.mock("../../../api/me", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../../api/me")>()),
  retryMe: () => false,
}));

const SAVED_NOTE = "Хадгалагдлаа";
const SAVE_BUTTON = "Хадгалах";
const READ_ONLY_NOTE = "Зөвхөн харах эрхтэй.";
const SOON_DAYS_ERROR = "Хугацаа 1-365 байх ёстой.";
const MAIN_TITLE = "Үндсэн мэдээлэл";
const SECTION_COUNT = 10;
const FORM_ERROR = "Тохиргоог хадгалах боломжгүй байна.";
const STRAY_ERROR = "Энэ талбар олдсонгүй.";
const WIDE_WIDTH = 1280;
const PHONE_WIDTH = 375;

function field(overrides: Partial<CompanyField> & Pick<CompanyField, "name" | "label" | "kind">): CompanyField {
  return { required: false, help: "", choices: [], value: "", min: null, max: null, ...overrides };
}

// The company page as the server gives it: the ten sections in form order, two module switches. The main section has
// no title (the server sends ""), so the page names it itself.
function companyAnswer(overrides: Partial<CompanyFormOut> = {}): CompanyFormOut {
  return {
    can_change: true,
    has_logo: false,
    is_new: false,
    logo_name: "",
    title: "Байгууллагын тохиргоо",
    modules: [
      { key: "slots", label: "Орон тоо", description: "Орон тооны төлөвлөгөө", effects: ["Орон тооны жагсаалт"], on: true },
      { key: "sql", label: "Туслах", description: "Асуулт, хариулт", effects: [], on: true },
    ],
    sections: [
      {
        key: "main",
        title: "",
        description: "",
        fields: [
          field({ name: "name", label: "Байгууллагын нэр", kind: "text", required: true, value: "Инфо Систем" }),
          field({ name: "director_name", label: "Захирлын нэр", kind: "text", value: "Бат" }),
        ],
      },
      {
        key: "letterhead",
        title: "Тушаалын дээд хэсэг (лого, хаяг)",
        description: "Тушаалын PDF-ийн дээд хэсгийн бланк.",
        fields: [
          field({ name: "letterhead_logo", label: "Лого", kind: "file" }),
          field({ name: "letterhead_lines", label: "Мөрүүд", kind: "textarea", value: "{company_name}" }),
          field({
            name: "letterhead_logo_place",
            label: "Лого байрлал",
            kind: "choice",
            choices: [["left", "Зүүн"], ["right", "Баруун"]],
            value: "left",
          }),
          field({
            name: "letterhead_text_align",
            label: "Текстийн зэрэглэл",
            kind: "choice",
            choices: [["left", "Зүүн"], ["center", "Төв"]],
            value: "left",
          }),
          field({
            name: "letterhead_logo_size",
            label: "Логын хэмжээ",
            kind: "choice",
            choices: [["small", "Жижиг"], ["medium", "Дунд"], ["large", "Том"]],
            value: "medium",
          }),
          field({ name: "letterhead_rule", label: "Доогуур зураас", kind: "checkbox", value: false }),
          field({ name: "letterhead_every_page", label: "Хуудас бүрт", kind: "checkbox", value: false }),
        ],
      },
      {
        key: "orders",
        title: "Тушаал шаардах өөрчлөлтүүд",
        description: "Сонгоогүй төрлийн өөрчлөлтийг тушаалгүйгээр хадгална.",
        fields: [field({ name: "order_hire", label: "Ажилд орох", kind: "checkbox", value: true })],
      },
      {
        key: "slots",
        title: "Орон тооны хязгаар",
        description: "",
        fields: [field({ name: "enforce_position_slots", label: "Орон тоог заах", kind: "checkbox", value: false })],
      },
      {
        key: "contracts",
        title: "Гэрээ, туршилтын хугацаа",
        description: "",
        fields: [
          field({ name: "soon_days", label: "Дуусах хугацаа", kind: "number", min: 1, max: 365, value: "30", help: "Хоногоор" }),
        ],
      },
      {
        key: "sql",
        title: "Туслахын өгөгдлийн хариулт",
        description: "",
        fields: [field({ name: "governed_sql_enabled", label: "SQL хариулт", kind: "checkbox", value: true })],
      },
      {
        key: "reports",
        title: "Тайлан",
        description: "",
        fields: [field({ name: "report_corrections", label: "Засвар оруулах", kind: "checkbox", value: false })],
      },
      {
        key: "own_info",
        title: "Өөрийн мэдээлэл",
        description: "Ажилтан өөрийн мэдээллээ засна.",
        fields: [
          field({
            name: "self_edit_approval_fields",
            label: "Баталгаажуулалт шаардах талбарууд",
            kind: "multichoice",
            choices: [["phone", "Утас"], ["address", "Хаяг"]],
            value: [],
          }),
        ],
      },
      {
        key: "modules",
        title: "Модулиуд",
        description: "Байгууллагадаа хэрэггүй хэсгийг унтрааж болно.",
        fields: [],
      },
      {
        key: "selfform",
        title: "Өөрөө бөглөх анкет",
        description: "",
        fields: [
          field({ name: "selfform_base_url", label: "Холбоосын суурь хаяг", kind: "url", value: "https://hr.example.mn" }),
          field({ name: "selfform_notice", label: "Мэдэгдэл", kind: "textarea", value: "" }),
          field({ name: "selfform_retention_days", label: "Хадгалах хугацаа", kind: "number", min: 1, max: 3650, value: "30" }),
          field({ name: "selfform_default_hours", label: "Анкетийн хугацаа", kind: "number", min: 1, max: 8760, value: "72" }),
        ],
      },
    ],
    ...overrides,
  };
}

let form: CompanyFormOut = companyAnswer();
// What the stubbed form GET answers: a body, or a refusal status (403, 404, 500).
let formStatus = 200;
// What the stubbed save POST answers; a test replaces it.
// The scroll targets the page asked for, in order, with their options (filled by the scrollIntoView mock).
const scrolled: { el: Element; options?: ScrollIntoViewOptions }[] = [];
const lastScrolled = (): Element | undefined => scrolled.at(-1)?.el;
let saveAnswer: () => Promise<unknown> = async () => ok({ ok: true, form_errors: [], field_errors: {} });

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/admin-app/company/"]}>
        <Routes>
          <Route path="/admin-app/company/" element={<CompanyFormPage />} />
          <Route path="/admin-app/" element={<div>home</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

// The FormData a save sent, read through the serializer the API client was given.
function sentForm(call: unknown[]): FormData {
  const options = call[1] as { body: { values_json: string; logo_clear: boolean }; bodySerializer: (b: unknown) => FormData };
  return options.bodySerializer(options.body);
}

function sentValues(call: unknown[]): Record<string, unknown> {
  return JSON.parse(String(sentForm(call).get("values_json")));
}

function saveButton() {
  return screen.queryByRole("button", { name: SAVE_BUTTON });
}

beforeEach(() => {
  form = companyAnswer();
  formStatus = 200;
  saveAnswer = async () => ok({ ok: true, form_errors: [], field_errors: {} });
  h.get.mockReset();
  h.post.mockReset();
  h.get.mockImplementation(async () =>
    formStatus === 200
      ? ok(form)
      : { data: undefined, error: {}, response: { ok: false, status: formStatus } },
  );
  h.post.mockImplementation(async () => saveAnswer());
  setUnsaved("company-form", false);
  // jsdom has no scrollIntoView; the mock records the element the page scrolls to.
  scrolled.length = 0;
  Element.prototype.scrollIntoView = function (this: Element, options?: ScrollIntoViewOptions) {
    scrolled.push({ el: this, options });
  };
});

afterEach(() => {
  cleanup();
  setUnsaved("company-form", false);
  Reflect.deleteProperty(window, "matchMedia");
  window.innerWidth = 1024;
});

describe("CompanyFormPage", () => {
  it("renders the ten sections, each with its title, and the jump list beside them", async () => {
    const { container } = renderPage();
    await screen.findByRole("heading", { name: "Байгууллагын тохиргоо" });
    expect(container.querySelectorAll('section[id^="company-"]')).toHaveLength(SECTION_COUNT);
    expect(screen.getByRole("heading", { name: MAIN_TITLE })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Тушаалын дээд хэсэг (лого, хаяг)" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Өөрөө бөглөх анкет" })).toBeTruthy();
    expect(screen.getByRole("navigation", { name: "Хэсгүүд" }).querySelectorAll("button")).toHaveLength(SECTION_COUNT);
  });

  it("scrolls to a section when its jump item is clicked", async () => {
    const { container } = renderPage();
    await screen.findByRole("heading", { name: "Байгууллагын тохиргоо" });
    fireEvent.click(screen.getByRole("button", { name: "Тайлан" }));
    const target = container.querySelector("#company-reports");
    expect(target).not.toBeNull();
    expect(lastScrolled()).toBe(target);
  });

  it("sets the unsaved flag on an edit and sends one save with only the page values and module switches", async () => {
    renderPage();
    const name = await screen.findByRole("textbox", { name: /Байгууллагын нэр/ });
    fireEvent.change(name, { target: { value: "Шинэ нэр" } });
    expect(isUnsaved("company-form")).toBe(true);

    fireEvent.click(saveButton() as HTMLElement);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/admin-company");

    const values = sentValues(h.post.mock.calls[0]);
    expect(values.name).toBe("Шинэ нэр");
    expect(values.module_slots).toBe(true);
    expect(values.module_sql).toBe(true);
    expect(values).not.toHaveProperty("letterhead_logo");
    expect(values).not.toHaveProperty("module");
    expect(await screen.findByText(SAVED_NOTE)).toBeTruthy();
  });

  it("keeps the typed value, shows the field error under its box and scrolls to the first error's section on a refused save", async () => {
    saveAnswer = async () => ok({ ok: false, form_errors: [], field_errors: { soon_days: [SOON_DAYS_ERROR] } });
    const { container } = renderPage();
    const soonDays = await screen.findByRole("textbox", { name: /Дуусах хугацаа/ });
    fireEvent.change(soonDays, { target: { value: "400" } });
    fireEvent.click(saveButton() as HTMLElement);

    expect(await screen.findByText(SOON_DAYS_ERROR)).toBeTruthy();
    expect((screen.getByRole("textbox", { name: /Дуусах хугацаа/ }) as HTMLInputElement).value).toBe("400");
    expect(lastScrolled()).toBe(container.querySelector("#company-contracts"));
  });

  it("shows the form's own errors at the top of the page and scrolls to no section", async () => {
    saveAnswer = async () => ok({ ok: false, form_errors: [FORM_ERROR], field_errors: {} });
    renderPage();
    fireEvent.click((await screen.findByRole("button", { name: SAVE_BUTTON })) as HTMLElement);
    expect(await screen.findByText(FORM_ERROR)).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain(FORM_ERROR);
    expect(lastScrolled()).toBeUndefined();
  });

  it("shows an error for a name no box shows at the top of the page", async () => {
    saveAnswer = async () => ok({ ok: false, form_errors: [], field_errors: { no_such_field: [STRAY_ERROR] } });
    renderPage();
    fireEvent.click((await screen.findByRole("button", { name: SAVE_BUTTON })) as HTMLElement);
    expect(await screen.findByText(STRAY_ERROR)).toBeTruthy();
    expect(lastScrolled()).toBeUndefined();
  });

  it("drops a ticked logo clear when a file is chosen, so the save sends the file and no clear", async () => {
    form = companyAnswer({ has_logo: true, logo_name: "old.png" });
    const { container } = renderPage();
    const clear = (await screen.findByRole("checkbox", { name: "Лого устгах" })) as HTMLInputElement;
    fireEvent.click(clear);
    expect(clear.checked).toBe(true);
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File(["png"], "new.png", { type: "image/png" })] } });
    expect((screen.getByRole("checkbox", { name: "Лого устгах" }) as HTMLInputElement).checked).toBe(false);
    fireEvent.click(saveButton() as HTMLElement);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    const sent = sentForm(h.post.mock.calls[0]);
    expect(sent.get("logo")).toBeInstanceOf(File);
    expect(sent.get("logo_clear")).toBe("false");
  });

  it("sends a clear alone as logo_clear true with no logo part", async () => {
    form = companyAnswer({ has_logo: true, logo_name: "old.png" });
    renderPage();
    fireEvent.click((await screen.findByRole("checkbox", { name: "Лого устгах" })) as HTMLElement);
    fireEvent.click(saveButton() as HTMLElement);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    const sent = sentForm(h.post.mock.calls[0]);
    expect(sent.get("logo_clear")).toBe("true");
    expect(sent.get("logo")).toBeNull();
  });

  it("empties the file input after a saved response, so the same file can be chosen again", async () => {
    const { container } = renderPage();
    await screen.findByRole("heading", { name: "Тушаалын дээд хэсэг (лого, хаяг)" });
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    const setValue = vi.fn();
    Object.defineProperty(input, "value", { configurable: true, get: () => "", set: setValue });
    const logo = new File(["png"], "logo.png", { type: "image/png" });
    fireEvent.change(input, { target: { files: [logo] } });
    fireEvent.click(saveButton() as HTMLElement);
    expect(await screen.findByText(SAVED_NOTE)).toBeTruthy();
    expect(setValue).toHaveBeenCalledWith("");
    fireEvent.change(input, { target: { files: [logo] } });
    fireEvent.click(saveButton() as HTMLElement);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(2));
    expect(sentForm(h.post.mock.calls[1]).get("logo")).toBeInstanceOf(File);
  });

  it("sets the page title and jumps at once when the person asked for reduced motion", async () => {
    window.matchMedia = ((query: string) => ({
      matches: query.includes("reduce"),
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
    })) as unknown as typeof window.matchMedia;
    renderPage();
    await screen.findByRole("heading", { name: "Байгууллагын тохиргоо" });
    expect(document.title).toBe("Байгууллагын тохиргоо · MACS Human Capital");
    fireEvent.click(screen.getByRole("button", { name: "Тайлан" }));
    expect(scrolled.at(-1)?.options?.behavior).toBe("auto");
  });

  it("sends a chosen logo as the logo part and clears the chosen file after a saved response", async () => {
    const { container } = renderPage();
    await screen.findByRole("heading", { name: "Тушаалын дээд хэсэг (лого, хаяг)" });
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    const logo = new File(["png"], "logo.png", { type: "image/png" });
    fireEvent.change(input, { target: { files: [logo] } });

    fireEvent.click(saveButton() as HTMLElement);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    const sent = sentForm(h.post.mock.calls[0]);
    expect(sent.get("logo")).toBeInstanceOf(File);
    expect(sent.get("logo_clear")).toBe("false");
    expect(await screen.findByText(SAVED_NOTE)).toBeTruthy();

    fireEvent.click(saveButton() as HTMLElement);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(2));
    expect(sentForm(h.post.mock.calls[1]).get("logo")).toBeNull();
  });

  it("shows no Save button, a read-only note and disabled boxes when the user may not change", async () => {
    form = companyAnswer({ can_change: false });
    renderPage();
    await screen.findByRole("heading", { name: "Байгууллагын тохиргоо" });
    expect(saveButton()).toBeNull();
    expect(screen.getByText(READ_ONLY_NOTE)).toBeTruthy();
    expect((screen.getByRole("textbox", { name: /Байгууллагын нэр/ }) as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByRole("textbox", { name: /Дуусах хугацаа/ }) as HTMLInputElement).disabled).toBe(true);
    const boxes = Array.from(document.querySelectorAll<HTMLInputElement>("input, textarea"));
    expect(boxes.length).toBeGreaterThan(0);
    expect(boxes.every((box) => box.disabled)).toBe(true);
  });

  it("shows the house Forbidden page when the form answers 403", async () => {
    formStatus = 403;
    renderPage();
    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
  });

  it("shows the house NotFound page when the form answers 404", async () => {
    formStatus = 404;
    renderPage();
    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
  });

  it("takes the sticky section list's top from the measured app header", async () => {
    const header = document.createElement("header");
    header.setAttribute("data-app-header", "");
    header.getBoundingClientRect = () => ({ bottom: 72 }) as DOMRect;
    document.body.appendChild(header);
    try {
      renderPage();
      await screen.findByRole("heading", { name: "Байгууллагын тохиргоо" });
      const holder = document.querySelector("[style*='--company-nav-top']") as HTMLElement | null;
      expect(holder?.style.getPropertyValue("--company-nav-top")).toBe("80px");
    } finally {
      header.remove();
    }
  });


  it("shows the section list as a row of chips on a phone", async () => {
    window.innerWidth = PHONE_WIDTH;
    renderPage();
    await screen.findByRole("heading", { name: "Байгууллагын тохиргоо" });
    const nav = screen.getByRole("navigation", { name: "Хэсгүүд" });
    expect(nav.getAttribute("data-layout")).toBe("chips");
    expect(nav.querySelector("ul")?.className).toContain("overflow-x-auto");
  });

  it("shows the section list as a column on a desktop", async () => {
    window.innerWidth = WIDE_WIDTH;
    renderPage();
    await screen.findByRole("heading", { name: "Байгууллагын тохиргоо" });
    expect(screen.getByRole("navigation", { name: "Хэсгүүд" }).getAttribute("data-layout")).toBe("list");
  });
});
