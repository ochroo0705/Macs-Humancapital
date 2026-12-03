import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import type { StaffImportPreviewOut } from "../../api/staffImport";

type StaffImportPreviewRow = StaffImportPreviewOut["rows"][number];
import { PreviewPage } from "./PreviewPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as in MapPage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

const ID = "3f1c2b7e-0a4d-4c8e-9b21-6d5e7a8f9012";
const PREVIEW_PATH = `/employees/import/${ID}/preview/`;
const UPLOAD_PATH = "/employees/import/";
const RESULT_PATH = `/employees/import/${ID}/result/`;
const MAP_PATH = `/employees/import/${ID}/map/`;
const BUSY_LINE = "Импорт явагдаж байна. Хэдэн секундын дараа хуудсаа шинэчилнэ үү.";
const COUNT_LINE = "Ажилтны тоо таарахгүй байна. Импорт хийгдсэнгүй. Тоог дахин бичнэ үү.";
const CLAIMED_LINE = "Энэ файлыг аль хэдийн импортолж байна эсвэл импортолсон байна.";
const EMPTY_LINE = "Файлд ажилтны мөр алга. Файлаа засаад дахин оруулна уу.";
const ERRORS_LINE =
  "Шинээр нэмэх ажилтан алга. Энэ товч ямар ч ажилтан нэмэхгүй. Алдаатай мөрүүдийг татах хуудас руу шилжинэ.";

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function refused(status: number, body: unknown) {
  return { data: undefined, error: body, response: { ok: false, status } };
}

function rowOf(overrides: Partial<StaffImportPreviewRow> = {}): StaffImportPreviewRow {
  return {
    number: 2,
    name: "Бат Дорж",
    identity: "УБ12345678",
    department: "Санхүү",
    position: "Нягтлан",
    status: "new",
    status_label: "Шинэ",
    note: "",
    ...overrides,
  };
}

function previewOf(overrides: Partial<StaffImportPreviewOut> = {}): StaffImportPreviewOut {
  return {
    filename: "staff.xlsx",
    busy: "",
    busy_link: false,
    new: 3,
    duplicates: 1,
    errors: 2,
    new_departments: ["Санхүү"],
    new_positions: ["Нягтлан"],
    ignored: [],
    lists: [],
    rows: [],
    total_rows: 0,
    confirm_above: 20,
    needs_confirm: false,
    can_download_rejected_instead: false,
    ...overrides,
  };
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

function renderPage(path = PREVIEW_PATH) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/employees/import/:id/preview/" element={<PreviewPage />} />
          <Route path="/employees/import/:id/result/" element={<p>result page</p>} />
          <Route path="/employees/import/:id/map/" element={<p>map page</p>} />
          <Route path="/employees/import/" element={<p>upload page</p>} />
          <Route path="*" element={<p>other page</p>} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

// The value under a count card's label (the label and the number are sibling paragraphs).
function cardValue(label: string): string {
  return screen.getByText(label).nextElementSibling?.textContent ?? "";
}

describe("PreviewPage", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
    h.get.mockImplementation(async () => ok(previewOf()));
    h.post.mockImplementation(async () => ok({ ok: true }));
  });

  afterEach(() => {
    cleanup();
  });

  it("shows counts, notes and the first 100 rows with the total line", async () => {
    h.get.mockImplementation(async () =>
      ok(
        previewOf({
          total_rows: 150,
          lists: [{ title: "Гэрээт ажилтан", total: 5, ok: 3, refused: 2, notes: ["Мөр 4: Регистр буруу"] }],
          rows: [rowOf()],
        }),
      ),
    );
    renderPage();

    expect(await screen.findByText("Шинээр нэмэх")).toBeTruthy();
    expect(cardValue("Шинээр нэмэх")).toBe("3");
    expect(cardValue("Давхардсан")).toBe("1");
    expect(cardValue("Алдаатай")).toBe("2");
    expect(screen.getByText("Шинээр үүсэх хэлтэс: Санхүү")).toBeTruthy();
    expect(screen.getByText("Шинээр үүсэх албан тушаал: Нягтлан")).toBeTruthy();
    expect(screen.getByText("Гэрээт ажилтан: 5 мөр, нэмэгдэх 3", { exact: false })).toBeTruthy();
    expect(screen.getByText("алгасагдах 2")).toBeTruthy();
    expect(screen.getByText("Мөр 4: Регистр буруу")).toBeTruthy();
    expect(screen.getByText("Бат Дорж")).toBeTruthy();
    expect(screen.getByText("Эхний 100 мөрийг харуулж байна. Нийт 150 мөр.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Баганыг засах" }).getAttribute("href")).toBe(MAP_PATH);
  });

  it("renders names with markup as text", async () => {
    const hostile = "<img src=x onerror=alert(1)>";
    h.get.mockImplementation(async () => ok(previewOf({ rows: [rowOf({ name: hostile })] })));
    const { container } = renderPage();

    expect(await screen.findByText(hostile)).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });

  it("needs the typed count above 20 and the button stays disabled until it is a number", async () => {
    h.get.mockImplementation(async () => ok(previewOf({ new: 25, needs_confirm: true })));
    renderPage();

    const input = (await screen.findByLabelText(/Импорт хийх 25 ажилтны тоог бичнэ үү/)) as HTMLInputElement;
    const button = screen.getByRole("button", { name: "25 ажилтныг импортлох" }) as HTMLButtonElement;
    expect(input.required).toBe(true);
    expect(button.disabled).toBe(true);

    fireEvent.change(input, { target: { value: "25" } });
    expect(button.disabled).toBe(false);

    fireEvent.change(input, { target: { value: "" } });
    expect(button.disabled).toBe(true);
  });

  it("sends the typed count and goes to the result on ok", async () => {
    h.get.mockImplementation(async () => ok(previewOf({ new: 25, needs_confirm: true })));
    renderPage();

    const input = await screen.findByLabelText(/Импорт хийх 25 ажилтны тоог бичнэ үү/);
    fireEvent.change(input, { target: { value: "25" } });
    fireEvent.click(screen.getByRole("button", { name: "25 ажилтныг импортлох" }));

    await waitFor(() => expect(screen.getByText("result page")).toBeTruthy());
    expect(h.post).toHaveBeenCalledTimes(1);
    expect(h.post.mock.calls[0][0]).toMatch(/\/run$/);
    expect(h.post.mock.calls[0][1].body).toEqual({ confirm_count: "25" });
    expect(screen.getByTestId("loc").textContent).toBe(RESULT_PATH);
  });

  it("shows the wrong-count line from the server and stays", async () => {
    h.get.mockImplementation(async () => ok(previewOf({ new: 25, needs_confirm: true })));
    h.post.mockImplementation(async () => ok({ ok: false, code: "count", detail: COUNT_LINE }));
    renderPage();

    fireEvent.change(await screen.findByLabelText(/Импорт хийх 25 ажилтны тоог бичнэ үү/), {
      target: { value: "24" },
    });
    fireEvent.click(screen.getByRole("button", { name: "25 ажилтныг импортлох" }));

    expect(await screen.findByText(COUNT_LINE)).toBeTruthy();
    expect(screen.getByTestId("loc").textContent).toBe(PREVIEW_PATH);
  });

  it("disables the run button while the request is open (a second click sends nothing)", async () => {
    h.post.mockImplementation(() => new Promise(() => {}));
    renderPage();

    const button = (await screen.findByRole("button", { name: "3 ажилтныг импортлох" })) as HTMLButtonElement;
    fireEvent.click(button);
    fireEvent.click(button);

    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(button.disabled).toBe(true));
    expect(h.post).toHaveBeenCalledTimes(1);
  });

  it("claimed or busy shows the server line", async () => {
    h.post.mockImplementation(async () => ok({ ok: false, code: "claimed", detail: CLAIMED_LINE }));
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "3 ажилтныг импортлох" }));

    expect(await screen.findByText(CLAIMED_LINE)).toBeTruthy();
    expect(screen.getByTestId("loc").textContent).toBe(PREVIEW_PATH);
  });

  it("errors-only state shows the download-rejected button text", async () => {
    h.get.mockImplementation(async () => ok(previewOf({ new: 0, errors: 2, duplicates: 0 })));
    renderPage();

    expect(await screen.findByText(ERRORS_LINE)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Алдаатай мөрүүдийг татаж авах" }));

    await waitFor(() => expect(screen.getByText("result page")).toBeTruthy());
    expect(h.post.mock.calls[0][1].body).toEqual({ confirm_count: "" });
  });

  it("empty file state disables the button and shows its line", async () => {
    h.get.mockImplementation(async () => ok(previewOf({ new: 0, errors: 0, duplicates: 0 })));
    renderPage();

    const button = (await screen.findByRole("button", { name: "Импортлох" })) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(screen.getByText(EMPTY_LINE)).toBeTruthy();
  });

  it("running draft shows only the busy line and the link when stale", async () => {
    h.get.mockImplementation(async () =>
      ok(previewOf({ busy: BUSY_LINE, busy_link: true, new: 0, errors: 0, duplicates: 0, rows: [] })),
    );
    renderPage();

    expect(await screen.findByText(BUSY_LINE)).toBeTruthy();
    expect(screen.queryByText("Шинээр нэмэх")).toBeNull();
    expect(screen.queryByRole("button", { name: "Импортлох" })).toBeNull();
    const link = screen.getByRole("link", { name: "Файл оруулах хуудас руу" });
    expect(link.getAttribute("href")).toBe(UPLOAD_PATH);
  });

  it("running draft that is still fresh shows the busy line without the upload link", async () => {
    h.get.mockImplementation(async () =>
      ok(previewOf({ busy: BUSY_LINE, busy_link: false, new: 0, errors: 0, duplicates: 0 })),
    );
    renderPage();

    expect(await screen.findByText(BUSY_LINE)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Файл оруулах хуудас руу" })).toBeNull();
  });

  it("an unreadable file goes back to the upload page with the line", async () => {
    const line = "Файлыг уншиж чадсангүй.";
    h.get.mockImplementation(async () => refused(409, { code: "unreadable", detail: line }));
    renderPage();

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe(UPLOAD_PATH));
    expect(screen.getByTestId("state").textContent).toBe(JSON.stringify({ notice: line }));
  });

  it("a wrong step navigates to the step the draft is at", async () => {
    h.get.mockImplementation(async () => refused(409, { code: "wrong_step", step: "map" }));
    renderPage();

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe(MAP_PATH));
  });

  it("a 403 shows the forbidden state", async () => {
    h.get.mockImplementation(async () => refused(403, { code: "forbidden", form_errors: ["x"] }));
    renderPage();

    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
  });

  it("the rows table shows the empty line when there are no rows", async () => {
    renderPage();

    const table = await screen.findByRole("table");
    expect(within(table).getByText("Мөр олдсонгүй.").className).toContain("text-slate-500");
  });

  it("a refused run reads the preview again so the count box appears, and the line stays", async () => {
    let reads = 0;
    h.get.mockImplementation(async () =>
      ok(++reads === 1 ? previewOf({ new: 18 }) : previewOf({ new: 25, needs_confirm: true })),
    );
    h.post.mockImplementation(async () => ok({ ok: false, code: "count", detail: COUNT_LINE }));
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "18 ажилтныг импортлох" }));

    expect(await screen.findByLabelText(/Импорт хийх 25 ажилтны тоог бичнэ үү/)).toBeTruthy();
    expect(screen.getByText(COUNT_LINE)).toBeTruthy();
    expect(screen.getByTestId("loc").textContent).toBe(PREVIEW_PATH);
  });

  it("a run answering wrong_step preview reads the preview again and shows the busy line", async () => {
    let reads = 0;
    h.get.mockImplementation(async () =>
      ok(++reads === 1 ? previewOf() : previewOf({ busy: BUSY_LINE, busy_link: false, new: 0, errors: 0, duplicates: 0 })),
    );
    h.post.mockImplementation(async () => refused(409, { code: "wrong_step", step: "preview" }));
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "3 ажилтныг импортлох" }));

    expect(await screen.findByText(BUSY_LINE)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "3 ажилтныг импортлох" })).toBeNull();
    expect(screen.getByTestId("loc").textContent).toBe(PREVIEW_PATH);
  });

  it("a run answering wrong_step result navigates to the result page", async () => {
    h.post.mockImplementation(async () => refused(409, { code: "wrong_step", step: "result" }));
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "3 ажилтныг импортлох" }));

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe(RESULT_PATH));
  });

  it("a run answering unreadable goes back to the upload page with the line", async () => {
    const line = "Файлыг уншиж чадсангүй.";
    h.post.mockImplementation(async () => refused(409, { code: "unreadable", detail: line }));
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "3 ажилтныг импортлох" }));

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe(UPLOAD_PATH));
    expect(screen.getByTestId("state").textContent).toBe(JSON.stringify({ notice: line }));
  });

  it("a run refused with 404 shows its line inline and stays", async () => {
    const line = "Драфт олдсонгүй.";
    h.post.mockImplementation(async () => refused(404, { code: "not_found", form_errors: [line] }));
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "3 ажилтныг импортлох" }));

    expect(await screen.findByText(line)).toBeTruthy();
    expect(screen.getByTestId("loc").textContent).toBe(PREVIEW_PATH);
  });

  it("an empty name renders an empty cell without crashing", async () => {
    h.get.mockImplementation(async () => ok(previewOf({ rows: [rowOf({ name: "" })] })));
    renderPage();

    const table = await screen.findByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(2);
    expect(within(table).getAllByRole("cell")[1].textContent).toBe("");
  });

  it("status pills show the label for new, duplicate and error rows", async () => {
    h.get.mockImplementation(async () =>
      ok(
        previewOf({
          rows: [
            rowOf({ number: 2, status: "new", status_label: "Шинэ" }),
            rowOf({ number: 3, name: "Дорж", status: "duplicate", status_label: "Давхардсан" }),
            rowOf({ number: 4, name: "Эрдэнэ", status: "error", status_label: "Алдаатай", note: "Регистр буруу" }),
          ],
        }),
      ),
    );
    renderPage();

    const table = await screen.findByRole("table");
    expect(within(table).getByText("Шинэ").className).toContain("bg-emerald-100");
    expect(within(table).getByText("Давхардсан").className).toContain("bg-amber-100");
    expect(within(table).getByText("Алдаатай").className).toContain("bg-red-50");
  });
});
