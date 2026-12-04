import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import type { StaffImportResultOut } from "../../api/staffImport";
import { ResultPage } from "./ResultPage";

// The API client is replaced by a stub that answers by path, so the real hooks run. The rejected-rows download is
// replaced: the test checks that the page calls the helper with the draft's id.
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), downloadRejected: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

vi.mock("../../api/staffImport", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api/staffImport")>()),
  downloadRejected: (...args: unknown[]) => h.downloadRejected(...args),
}));

const ID = "3f1c2b7e-0a4d-4c8e-9b21-6d5e7a8f9012";
const RESULT_PATH = `/employees/import/${ID}/result/`;
const PREVIEW_PATH = `/employees/import/${ID}/preview/`;
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function refused(status: number, body: unknown) {
  return { data: undefined, error: body, response: { ok: false, status } };
}

function resultOf(overrides: Partial<StaffImportResultOut> = {}): StaffImportResultOut {
  return {
    filename: "staff.xlsx",
    finished_on: "2026-12-01",
    created: 4,
    duplicates: 1,
    rejected: 2,
    list_results: [{ title: "Гэрээт ажилтан", added: 3, refused: 1 }],
    list_refused: 1,
    can_download_rejected: true,
    ...overrides,
  };
}

function Probe() {
  const location = useLocation();
  return <div data-testid="loc">{location.pathname}</div>;
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[RESULT_PATH]}>
        <Routes>
          <Route path="/employees/import/:id/result/" element={<ResultPage />} />
          <Route path="/employees/import/:id/preview/" element={<p>preview page</p>} />
          <Route path="/employees/import/:id/map/" element={<p>map page</p>} />
          <Route path="/employees/import/" element={<p>upload page</p>} />
          <Route path="*" element={<p>other page</p>} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

// The value under a count card's label (the label and the number are sibling paragraphs). A table header can share
// the label, so only the label inside a card counts.
function cardValue(label: string): string {
  const card = screen.getAllByText(label).find((element) => element.parentElement?.classList.contains("card-soft"));
  return card?.nextElementSibling?.textContent ?? "";
}

describe("ResultPage", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
    h.downloadRejected.mockReset();
    h.downloadRejected.mockResolvedValue(undefined);
    h.get.mockImplementation(async () => ok(resultOf()));
  });

  afterEach(() => {
    cleanup();
  });

  it("shows the numbers, list results and the rejected-rows block with its count", async () => {
    renderPage();

    expect(await screen.findByRole("link", { name: "Ажилтнуудын жагсаалт" })).toBeTruthy();
    expect(cardValue("Нэмэгдсэн")).toBe("4");
    expect(cardValue("Давхардсан")).toBe("1");
    expect(cardValue("Алдаатай")).toBe("2");
    expect(screen.getByText("Файл: staff.xlsx · Импорт хийсэн: 2026-12-01")).toBeTruthy();
    expect(screen.getByRole("table")).toBeTruthy();
    expect(screen.getByText("Гэрээт ажилтан")).toBeTruthy();
    expect(
      screen.getByText(
        /Алдаатай 2 мөрийг Excel файлаар татаж, засаад дахин оруулна уу\. .*Жагсаалтын хуудасны 1 нэмэгдээгүй мөр мөн файлд байна/,
      ),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Алдаатай мөрийг татах" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ажилтнуудын жагсаалт" }).getAttribute("href")).toBe("/employees/");
    expect(screen.getByRole("link", { name: "Өөр файл импортлох" }).getAttribute("href")).toBe("/employees/import/");
  });

  it("rejected download calls downloadRejected", async () => {
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Алдаатай мөрийг татах" }));

    await waitFor(() => expect(h.downloadRejected).toHaveBeenCalledWith(ID));
  });

  it("a failed rejected download shows its line", async () => {
    h.downloadRejected.mockRejectedValue(new Error("network"));
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Алдаатай мөрийг татах" }));

    expect(await screen.findByText(LOAD_FAILED)).toBeTruthy();
  });

  it("with only refused list rows shows the second block", async () => {
    h.get.mockImplementation(async () =>
      ok(resultOf({ rejected: 0, created: 4, list_refused: 1, can_download_rejected: true })),
    );
    renderPage();

    expect(
      await screen.findByText(
        "Жагсаалтын хуудасны 1 мөр нэмэгдсэнгүй. Тэдгээрийг Excel файлаар татаж, алдааг нь «Алдаа» баганаас уншаад ажилтны «Хувийн мэдээлэл» хэсэгт гараар нэмнэ үү.",
      ),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Нэмэгдээгүй мөрийг татах" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Алдаатай мөрийг татах" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Нэмэгдээгүй мөрийг татах" }));
    await waitFor(() => expect(h.downloadRejected).toHaveBeenCalledWith(ID));
  });

  it("shows no rejected block when the rejected rows cannot be downloaded", async () => {
    h.get.mockImplementation(async () =>
      ok(resultOf({ rejected: 0, list_results: [], list_refused: 0, can_download_rejected: false })),
    );
    renderPage();

    expect(await screen.findByRole("link", { name: "Ажилтнуудын жагсаалт" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Алдаатай мөрийг татах" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Нэмэгдээгүй мөрийг татах" })).toBeNull();
  });

  it("on 409 navigates to the right step", async () => {
    h.get.mockImplementation(async () => refused(409, { code: "wrong_step", step: "preview" }));
    renderPage();

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe(PREVIEW_PATH));
  });
});
