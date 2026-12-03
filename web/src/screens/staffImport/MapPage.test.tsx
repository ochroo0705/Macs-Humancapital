import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import type { StaffImportMapOut } from "../../api/staffImport";
import { MapPage } from "./MapPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as in UploadPage.test.tsx).
const h = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  map: (): unknown => null,
  ai: (): unknown => null,
}));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

const ID = "3f1c2b7e-0a4d-4c8e-9b21-6d5e7a8f9012";
const MAP_PATH = `/employees/import/${ID}/map/`;
const PREVIEW_PATH = `/employees/import/${ID}/preview/`;
const UPLOAD_PATH = "/employees/import/";
const SAVE_BUTTON = "Урьдчилан харах";
const RELOAD_BUTTON = "Дахин уншуулах";
const AI_BADGE = "AI санал болгосон — шалгана уу";

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function refused(status: number, body: unknown) {
  return { data: undefined, error: body, response: { ok: false, status } };
}

function mapOf(overrides: Partial<StaffImportMapOut> = {}): StaffImportMapOut {
  return {
    ai_pending: false,
    allow_salary: false,
    choices: { branches: ["Төв салбар"], countries: ["Монгол", "Солонгос"], departments: ["Санхүү"], positions: [] },
    columns: [
      { index: 0, label: "Овог", key: "family_name", ai: false },
      { index: 1, label: "Нэр", key: "given_name", ai: false },
    ],
    date_format: "iso",
    date_formats: [
      { value: "iso", label: "ЖЖЖЖ-СС-ӨӨ" },
      { value: "dmy", label: "ӨӨ-СС-ЖЖЖЖ" },
    ],
    defaults: { start: "", department: "", position: "", branch: "", citizenship: "", work_conditions: "" },
    fields: [
      { key: "family_name", label: "Овог" },
      { key: "given_name", label: "Нэр" },
      { key: "department", label: "Хэлтэс" },
      { key: "position", label: "Албан тушаал" },
    ],
    filename: "staff.xlsx",
    header_max: 10,
    header_rows: 1,
    ignored: [],
    sheet: "Sheet1",
    sheet_names: ["Sheet1"],
    work_condition_choices: ["Хэвийн", "Хүнд", "Бусад"],
    ...overrides,
  };
}

function answer(path: string): Promise<unknown> {
  return path.endsWith("/map/ai") ? (h.ai() as Promise<unknown>) : Promise.resolve(h.map());
}

function Probe() {
  const location = useLocation();
  return (
    <>
      <div data-testid="loc">{location.pathname}</div>
      <div data-testid="state">{JSON.stringify(location.state ?? null)}</div>
    </>
  );
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[MAP_PATH]}>
        <Routes>
          <Route path="/employees/import/:id/map/" element={<MapPage />} />
          <Route path="*" element={<p>other page</p>} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

// The native select behind the Select widget that has this aria-label.
function columnSelect(label: string): HTMLSelectElement {
  return screen.getByRole("combobox", { name: label }) as HTMLSelectElement;
}

// Opens a click-list select and picks one of its options.
function pick(label: string, option: string) {
  fireEvent.mouseDown(screen.getByRole("combobox", { name: label }));
  fireEvent.click(within(screen.getByRole("listbox")).getByRole("option", { name: option }));
}

describe("MapPage", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
    h.get.mockImplementation((path: string) => answer(path));
    h.post.mockImplementation(async (path: string) =>
      path.endsWith("/reread") ? ok({ ok: true, errors: [] }) : ok({ ok: true, errors: [], missing: [] }),
    );
    h.map = () => ok(mapOf());
    h.ai = () => ok({ failed: false, suggestions: {} });
    document.title = "Info HR";
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("MapPage shows the plain matches at once and the waiting line while the guesses load", async () => {
    h.map = () => ok(mapOf({ ai_pending: true, columns: [{ index: 0, label: "Овог", key: "family_name", ai: false }] }));
    h.ai = () => new Promise(() => {});
    renderPage();

    expect(await screen.findByText(/AI үлдсэн баганыг тааруулж байна/)).toBeTruthy();
    expect(columnSelect("Багана: Овог").value).toBe("family_name");
  });

  it("MapPage shows the done line with the count and the failed line on a failure", async () => {
    h.map = () =>
      ok(
        mapOf({
          ai_pending: true,
          columns: [
            { index: 0, label: "Овог", key: "", ai: false },
            { index: 1, label: "Нэр", key: "given_name", ai: false },
          ],
        }),
      );
    h.ai = () => ok({ failed: false, suggestions: { "0": "family_name" } });
    renderPage();

    expect(await screen.findByText("AI 1 баганыг тааруулав («AI» тэмдэгтэй). Шалгаад засна уу.")).toBeTruthy();
    expect(columnSelect("Багана: Овог").value).toBe("family_name");
    expect(screen.getByTitle(AI_BADGE)).toBeTruthy();
  });

  it("MapPage shows the failed line on a provider failure", async () => {
    h.map = () => ok(mapOf({ ai_pending: true, columns: [{ index: 0, label: "Овог", key: "", ai: false }] }));
    h.ai = () => ok({ failed: true, suggestions: {} });
    renderPage();

    expect(await screen.findByText("AI санал өгч чадсангүй. Үлдсэн баганыг гараар холбоно уу.")).toBeTruthy();
    expect(screen.queryByTitle(AI_BADGE)).toBeNull();
  });

  it("MapPage does not write after unmount (guesses resolve late)", async () => {
    const errors = vi.spyOn(console, "error").mockImplementation(() => {});
    let answerLate: (value: unknown) => void = () => {};
    h.map = () => ok(mapOf({ ai_pending: true, columns: [{ index: 0, label: "Овог", key: "", ai: false }] }));
    h.ai = () => new Promise((resolve) => (answerLate = resolve));
    const view = renderPage();
    await screen.findByText(/AI үлдсэн баганыг тааруулж байна/);

    view.unmount();
    answerLate(ok({ failed: false, suggestions: { "0": "family_name" } }));
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(h.get.mock.calls.filter(([path]) => String(path).endsWith("/map/ai"))).toHaveLength(1);
    expect(errors).not.toHaveBeenCalled();
  });

  it("MapPage does not overwrite a choice the user made while the guesses were loading", async () => {
    let answerLate: (value: unknown) => void = () => {};
    h.map = () => ok(mapOf({ ai_pending: true, columns: [{ index: 0, label: "Овог", key: "", ai: false }] }));
    h.ai = () => new Promise((resolve) => (answerLate = resolve));
    renderPage();
    await screen.findByText(/AI үлдсэн баганыг тааруулж байна/);

    pick("Багана: Овог", "Нэр");
    answerLate(ok({ failed: false, suggestions: { "0": "family_name" } }));

    expect(await screen.findByText("AI нэмж тааруулах багана олсонгүй.")).toBeTruthy();
    expect(columnSelect("Багана: Овог").value).toBe("given_name");
    expect(screen.queryByTitle(AI_BADGE)).toBeNull();
  });

  it("changing an AI-filled select removes its badge", async () => {
    h.map = () => ok(mapOf({ columns: [{ index: 0, label: "Овог", key: "family_name", ai: true }] }));
    renderPage();

    expect(await screen.findByTitle(AI_BADGE)).toBeTruthy();
    pick("Багана: Овог", "Хэлтэс");

    expect(columnSelect("Багана: Овог").value).toBe("department");
    expect(screen.queryByTitle(AI_BADGE)).toBeNull();
  });

  it("MapPage save ok goes to the preview page", async () => {
    renderPage();
    await screen.findByRole("combobox", { name: "Багана: Овог" });

    fireEvent.click(screen.getByRole("button", { name: SAVE_BUTTON }));

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe(PREVIEW_PATH));
    const [path, options] = h.post.mock.calls[0] as [string, { params: unknown; body: unknown }];
    expect(path).toBe("/api/v1/staff-import/{pk}/map");
    expect(options.params).toEqual({ path: { pk: ID } });
    expect(options.body).toEqual({
      columns: { "0": "family_name", "1": "given_name" },
      defaults: { start: "", department: "", position: "", branch: "", citizenship: "", work_conditions: "" },
      date_format: "iso",
      ai: {},
    });
  });

  it("MapPage save refusal shows the errors and missing lists and keeps the typed values", async () => {
    h.post.mockImplementation(async () =>
      ok({ ok: false, errors: ["Анх ажилд орсон огноо буруу байна."], missing: ["Овог"] }),
    );
    renderPage();
    const department = await screen.findByLabelText(/^Хэлтэс/);
    fireEvent.change(department, { target: { value: "Санхүү" } });

    fireEvent.click(screen.getByRole("button", { name: SAVE_BUTTON }));

    expect(await screen.findByText("Анх ажилд орсон огноо буруу байна.")).toBeTruthy();
    expect(screen.getByText("Дараах заавал талбарт багана холбох эсвэл утга өгөх шаардлагатай:")).toBeTruthy();
    const missingBox = screen.getByText("Дараах заавал талбарт багана холбох эсвэл утга өгөх шаардлагатай:").closest("div");
    expect(within(missingBox as HTMLElement).getByText("Овог")).toBeTruthy();
    expect(screen.getByTestId("loc").textContent).toBe(MAP_PATH);
    expect((screen.getByLabelText(/^Хэлтэс/) as HTMLInputElement).value).toBe("Санхүү");
  });

  it("MapPage re-read form posts the sheet and header rows then reloads the columns and clears the mapping", async () => {
    h.map = () => ok(mapOf({ sheet_names: ["Sheet1", "Sheet2"] }));
    renderPage();
    await screen.findByRole("combobox", { name: "Багана: Овог" });

    pick("Хуудас", "Sheet2");
    fireEvent.change(screen.getByLabelText(/Толгой мөрийн тоо/), { target: { value: "2" } });
    h.map = () =>
      ok(
        mapOf({
          sheet: "Sheet2",
          header_rows: 2,
          sheet_names: ["Sheet1", "Sheet2"],
          columns: [{ index: 0, label: "Нэр", key: "", ai: false }],
        }),
      );
    fireEvent.click(screen.getByRole("button", { name: RELOAD_BUTTON }));

    await waitFor(() => expect(screen.queryByRole("combobox", { name: "Багана: Овог" })).toBeNull());
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/staff-import/{pk}/map/reread");
    expect((h.post.mock.calls[0][1] as { body: unknown }).body).toEqual({ sheet: "Sheet2", header_rows: 2 });
    expect(columnSelect("Багана: Нэр").value).toBe("");
  });

  it("MapPage hides the sheet select for a one-sheet file", async () => {
    renderPage();
    await screen.findByRole("combobox", { name: "Багана: Овог" });

    expect(screen.queryByLabelText("Хуудас")).toBeNull();
    const hidden = document.querySelector<HTMLInputElement>('input[type="hidden"][name="sheet"]');
    expect(hidden?.value).toBe("Sheet1");
  });

  it("MapPage unnamed column shows Bagana N", async () => {
    h.map = () => ok(mapOf({ columns: [{ index: 2, label: "", key: "", ai: false }] }));
    renderPage();

    expect(await screen.findByText("Багана 3")).toBeTruthy();
    expect(screen.getByRole("combobox", { name: "Багана: Багана 3" })).toBeTruthy();
  });

  it("MapPage renders a markup heading as text", async () => {
    const markup = '<img src="x" onerror="alert(1)">';
    h.map = () => ok(mapOf({ columns: [{ index: 0, label: markup, key: "", ai: false }] }));
    const { container } = renderPage();

    expect(await screen.findByText(markup)).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });

  it("MapPage on a 409 wrong_step navigates", async () => {
    h.map = () => refused(409, { code: "wrong_step", step: "preview" });
    renderPage();

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe(PREVIEW_PATH));
  });

  it("MapPage on a 409 unreadable goes back to the upload page with its line", async () => {
    const line = "Файлыг уншиж чадсангүй. Файлыг дахин оруулна уу.";
    h.map = () => refused(409, { code: "unreadable", detail: line });
    renderPage();

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe(UPLOAD_PATH));
    expect(JSON.parse(screen.getByTestId("state").textContent ?? "null")).toEqual({ notice: line });
  });

  it("MapPage shows the forbidden state for a 403", async () => {
    h.map = () => refused(403, { code: "forbidden", form_errors: ["x"] });
    renderPage();

    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
  });

  it("MapPage renders a repeated department or position name without a duplicate-key warning", async () => {
    const errors = vi.spyOn(console, "error").mockImplementation(() => {});
    h.map = () =>
      ok(
        mapOf({
          choices: {
            branches: [],
            countries: [],
            departments: ["Санхүү", "Санхүү"],
            positions: ["Нярав", "Нярав"],
          },
        }),
      );
    const { container } = renderPage();
    await screen.findByRole("combobox", { name: "Багана: Овог" });

    expect(container.querySelectorAll("#department-options option")).toHaveLength(2);
    expect(container.querySelectorAll("#position-options option")).toHaveLength(2);
    const sameKey = errors.mock.calls.filter((call) => String(call[0]).includes("same key"));
    expect(sameKey).toHaveLength(0);
  });

  it("MapPage shows the not found page for a 404", async () => {
    h.map = () => refused(404, { code: "not_found", form_errors: ["Хуудас олдсонгүй"] });
    renderPage();

    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
  });
});
