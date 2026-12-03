import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation, useNavigationType } from "react-router";
import { UploadPage } from "./UploadPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as in LeavePage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), downloadTemplate: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

// Only the template download is replaced: the test checks that the page calls the helper.
vi.mock("../../api/staffImport", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api/staffImport")>()),
  downloadTemplate: (...args: unknown[]) => h.downloadTemplate(...args),
}));

const ID = "3f1c2b7e-0a4d-4c8e-9b21-6d5e7a8f9012";
const FILE_LINE = "Зөвхөн .xlsx файл оруулна уу.";
const SIZE_LINE = "Файл хэт том байна. Дээд хэмжээ 5 МБ.";

const RECENT = {
  id: ID,
  filename: "staff-2026.xlsx",
  finished_on: "2026-11-30",
  created: 12,
  duplicates: 3,
  rejected: 1,
};

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function refused(status: number, body: unknown) {
  return { data: undefined, error: body, response: { ok: false, status } };
}

function Probe() {
  const location = useLocation();
  const navType = useNavigationType();
  return (
    <>
      <div data-testid="loc">{location.pathname}</div>
      <div data-testid="nav">{navType}</div>
      <div data-testid="state">{JSON.stringify(location.state ?? null)}</div>
    </>
  );
}

type Entry = string | { pathname: string; state: unknown };

function renderPage(entry: Entry = "/employees/import/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entry]}>
        <Routes>
          <Route path="/employees/import/" element={<UploadPage />} />
          <Route path="*" element={<p>other page</p>} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

// Chooses a file in the page's file box (the sr-only input inside it).
function choose(container: HTMLElement, file: File) {
  const input = container.querySelector<HTMLInputElement>('input[type="file"]');
  if (!input) throw new Error("no file input");
  fireEvent.change(input, { target: { files: [file] } });
}

function submit() {
  fireEvent.click(screen.getByRole("button", { name: "Үргэлжлүүлэх" }));
}

describe("UploadPage", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
    h.downloadTemplate.mockReset();
    h.downloadTemplate.mockResolvedValue(undefined);
    h.get.mockImplementation(async () => ok({ recent: [] }));
    document.title = "Info HR";
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("shows the file line from a 400 under the box and keeps the page", async () => {
    h.post.mockImplementation(async () =>
      refused(400, { code: "invalid", form_errors: [], field_errors: { file: [FILE_LINE] } }),
    );
    const { container } = renderPage();
    choose(container, new File(["x"], "staff.xlsx"));

    submit();

    expect(await screen.findByText(FILE_LINE)).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1, name: "Ажилтан импортлох" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Үргэлжлүүлэх" })).toBeTruthy();
    expect(screen.getByTestId("loc").textContent).toBe("/employees/import/");
  });

  it("navigates to the map page with the new id", async () => {
    h.post.mockImplementation(async () => ok({ id: ID }));
    const { container } = renderPage();
    choose(container, new File(["x"], "staff.xlsx"));

    submit();

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe(`/employees/import/${ID}/map/`));
  });

  it("refuses a non-xlsx name before sending", async () => {
    const { container } = renderPage();
    choose(container, new File(["x"], "staff.csv"));

    submit();

    expect(await screen.findByText(FILE_LINE)).toBeTruthy();
    expect(h.post).not.toHaveBeenCalled();
    expect(screen.getByTestId("loc").textContent).toBe("/employees/import/");
  });

  it("asks for a file before sending when none is chosen", async () => {
    renderPage();

    submit();

    expect(await screen.findByText("Файлаа сонгоно уу.")).toBeTruthy();
    expect(h.post).not.toHaveBeenCalled();
  });

  it("the recent table links each row to its result", async () => {
    h.get.mockImplementation(async () => ok({ recent: [RECENT] }));
    renderPage();

    const detail = await screen.findByRole("link", { name: "Дэлгэрэнгүй" });
    expect(detail.getAttribute("href")).toBe(`/employees/import/${ID}/result/`);
    expect(screen.getByText("staff-2026.xlsx")).toBeTruthy();

    fireEvent.click(screen.getByText("staff-2026.xlsx"));
    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe(`/employees/import/${ID}/result/`));
  });

  it("the recent table shows the empty line when nothing was imported", async () => {
    renderPage();

    expect(await screen.findByText("Импортолсон файл алга.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Сүүлд импортолсон" })).toBeTruthy();
  });

  it("the template link downloads through the helper", async () => {
    renderPage();
    await screen.findByText("Импортолсон файл алга.");

    fireEvent.click(screen.getByRole("button", { name: "Загвар татах" }));

    await waitFor(() => expect(h.downloadTemplate).toHaveBeenCalledTimes(1));
  });

  it("shows the forbidden state for a 403", async () => {
    h.get.mockImplementation(async () => refused(403, { code: "forbidden", form_errors: ["x"] }));
    renderPage();

    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
  });

  it("shows the notice a step sent with the redirect, then clears it from the history entry", async () => {
    const line = "Файлыг уншиж чадсангүй. Файлыг дахин оруулна уу.";
    renderPage({ pathname: "/employees/import/", state: { notice: line } });

    expect(screen.getByText(line)).toBeTruthy();
    await waitFor(() => expect(screen.getByTestId("state").textContent).toBe("null"));
    expect(screen.getByText(line)).toBeTruthy();
  });

  it("an upload 403 shows the forbidden state", async () => {
    h.post.mockImplementation(async () => refused(403, { code: "forbidden", form_errors: ["x"] }));
    const { container } = renderPage();
    choose(container, new File(["x"], "staff.xlsx"));

    submit();

    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
  });

  it("a non-file 400 shows its line above the form and keeps the file", async () => {
    const line = "Файлын хэлбэр буруу байна.";
    h.post.mockImplementation(async () => refused(400, { code: "invalid", form_errors: [line], field_errors: {} }));
    const { container } = renderPage();
    choose(container, new File(["x"], "staff.xlsx"));

    submit();

    expect(await screen.findByText(line)).toBeTruthy();
    expect(screen.getByText("staff.xlsx")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Үргэлжлүүлэх" })).toBeTruthy();
  });

  it("a failed template download shows the load line in the form", async () => {
    h.downloadTemplate.mockRejectedValue(new Error("staff import request failed"));
    renderPage();
    await screen.findByText("Импортолсон файл алга.");

    fireEvent.click(screen.getByRole("button", { name: "Загвар татах" }));

    expect(await screen.findByText("Мэдээлэл ачаалж чадсангүй.")).toBeTruthy();
  });
});
