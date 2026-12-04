import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import type { ReviewListOut } from "../../../api/adminReview";
import { ReviewListPage } from "./ReviewListPage";

// The API client is replaced by a stub that answers by path, so the real hooks run (as in AdminListPage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

const COLUMNS = [
  { name: "question", label: "Асуулт", kind: "text" as const },
  { name: "sent_on", label: "Огноо", kind: "date" as const },
];

const ROWS = [
  { id: 4, cells: ["Хүсэлт 4", "2026-11-30"], flags: [] },
  { id: 9, cells: ["Хүсэлт 9", "2026-11-29"], flags: ["inactive"] },
];

const QUEUE_ACTIONS = [
  { name: "approve", label: "Зөвшөөрөх", confirm: "" },
  { name: "reject", label: "Татгалзах", confirm: "Сонгосон асуултуудыг татгалзах уу?" },
];

// The list answer as the server gives it; a test changes only the fields it needs.
function listAnswer(overrides: Partial<ReviewListOut> = {}): ReviewListOut {
  return {
    slug: "verified-queries",
    label: "Шалгах дараалал",
    columns: COLUMNS,
    filters: [],
    rows: ROWS,
    page: 1,
    pages: 1,
    total: 2,
    q: "",
    filter_values: {},
    actions: QUEUE_ACTIONS,
    can_add: false,
    ...overrides,
  };
}

let answer: () => { data?: ReviewListOut; status: number } = () => ({ data: listAnswer(), status: 200 });
let actionAnswer: () => { data?: unknown; status: number } = () => ({
  data: { done: 1, skipped: 0, refused: [] },
  status: 200,
});

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

// A refusal as the API answers it: a JSON body (so it is not taken for Django's HTML CSRF page).
function failed(status: number) {
  const headers = new Headers({ "content-type": "application/json" });
  return { data: undefined, error: { code: "forbidden" }, response: { ok: false, status, headers } };
}

// Shows the router's address, so a test can read what the URL became.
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
          <Route path="/admin-app/:slug/" element={<ReviewListPage />} />
          <Route path="/admin-app/:slug/:id/" element={null} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function location(): string {
  return screen.getByTestId("loc").textContent ?? "";
}

describe("ReviewListPage", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
    h.get.mockImplementation(async () => {
      const result = answer();
      if (result.data === undefined) return failed(result.status);
      return ok(result.data);
    });
    h.post.mockImplementation(async () => {
      const result = actionAnswer();
      if (result.data === undefined) return failed(result.status);
      return ok(result.data);
    });
  });

  afterEach(() => {
    cleanup();
    answer = () => ({ data: listAnswer(), status: 200 });
    actionAnswer = () => ({ data: { done: 1, skipped: 0, refused: [] }, status: 200 });
  });

  it("shows no tick column and no action bar for a read-only list", async () => {
    answer = () => ({ data: listAnswer({ actions: [] }), status: 200 });
    renderPage("/admin-app/verified-queries/");

    expect(await screen.findByText("Хүсэлт 4")).toBeTruthy();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.queryByText(/сонгосонд/)).toBeNull();
  });

  it("shows the action bar after one row is ticked", async () => {
    renderPage("/admin-app/verified-queries/");

    await screen.findByText("Хүсэлт 4");
    expect(screen.queryByText(/сонгосонд/)).toBeNull();
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    expect(screen.getByRole("button", { name: "Зөвшөөрөх сонгосонд (1)" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Татгалзах сонгосонд (1)" })).toBeTruthy();
  });

  it("asks first before reject, and sends nothing until it is confirmed", async () => {
    renderPage("/admin-app/verified-queries/");

    await screen.findByText("Хүсэлт 4");
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    fireEvent.click(screen.getByRole("button", { name: "Татгалзах сонгосонд (1)" }));

    expect(screen.getByText("Сонгосон асуултуудыг татгалзах уу?")).toBeTruthy();
    expect(h.post).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Тийм" }));
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    const [path, init] = h.post.mock.calls[0] as [string, { params: { path: { slug: string } }; body: unknown }];
    expect(path).toBe("/api/v1/admin-review/{slug}/actions");
    expect(init.params.path.slug).toBe("verified-queries");
    expect(init.body).toEqual({ action: "reject", ids: [4] });
  });

  it("sends an action without a confirm straight away and shows the result line with the refused reasons", async () => {
    actionAnswer = () => ({
      data: { done: 1, skipped: 1, refused: ["Өөрийн санал зөвшөөрөгдөхгүй."] },
      status: 200,
    });
    renderPage("/admin-app/verified-queries/");

    await screen.findByText("Хүсэлт 4");
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    fireEvent.click(screen.getByRole("button", { name: "Зөвшөөрөх сонгосонд (1)" }));

    const status = await screen.findByRole("status");
    await waitFor(() => expect(status.textContent).toContain("1 зөвшөөрлөө, 1 алгаслаа"));
    expect(status.textContent).toContain("Өөрийн санал зөвшөөрөгдөхгүй.");
    expect(h.post).toHaveBeenCalledTimes(1);
  });

  it("a 403 on an action shows the house forbidden line and changes nothing", async () => {
    actionAnswer = () => ({ data: undefined, status: 403 });
    renderPage("/admin-app/verified-queries/");

    await screen.findByText("Хүсэлт 4");
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    fireEvent.click(screen.getByRole("button", { name: "Зөвшөөрөх сонгосонд (1)" }));

    expect(
      await screen.findByText(
        "Энэ хуудсыг үзэх эрх танд олгогдоогүй байна. Хэрэв хэрэгтэй бол системийн админд хандана уу.",
      ),
    ).toBeTruthy();
  });

  it("a filter change clears the ticks and goes to page 1", async () => {
    answer = () => ({
      data: listAnswer({
        page: 2,
        pages: 3,
        total: 101,
        filters: [
          {
            name: "status",
            label: "Төлөв",
            choices: [
              { value: "PROPOSED", label: "Санал болгосон" },
              { value: "APPROVED", label: "Зөвшөөрсөн" },
            ],
          },
        ],
      }),
      status: 200,
    });
    renderPage("/admin-app/verified-queries/?page=2");

    await screen.findByText("Хүсэлт 4");
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    expect(screen.getByRole("button", { name: "Зөвшөөрөх сонгосонд (1)" })).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Төлөв"), { target: { value: "APPROVED" } });

    await waitFor(() => expect(location()).toBe("/admin-app/verified-queries/?f.status=APPROVED"));
    await waitFor(() => expect(screen.queryByRole("button", { name: /сонгосонд/ })).toBeNull());
    expect((screen.getAllByRole("checkbox")[0] as HTMLInputElement).checked).toBe(false);
  });

  it("the Засах link of a help question is at least 44 px high (min-h-11)", async () => {
    answer = () => ({
      data: listAnswer({ slug: "help-questions", label: "Асуулт", actions: [], can_add: true }),
      status: 200,
    });
    renderPage("/admin-app/help-questions/");

    const link = (await screen.findAllByRole("link", { name: "Засах" }))[0];
    expect(link.className).toContain("min-h-11");
    expect(link.getAttribute("href")).toBe("/admin-app/help-examples/new/?source=4");
  });

  it("a row of the help-examples list opens its correction form", async () => {
    answer = () => ({
      data: listAnswer({ slug: "help-examples", label: "Жишээ", actions: [] }),
      status: 200,
    });
    renderPage("/admin-app/help-examples/");

    fireEvent.click(await screen.findByText("Хүсэлт 4"));
    await waitFor(() => expect(location()).toBe("/admin-app/help-examples/4/"));
  });
});
