import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { TabStrip } from "./TabStrip";
import { confirm } from "../../widgets/confirm";

// The API client is replaced by a stub that answers by path, so the real write hooks run (as WorkspacePage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

vi.mock("../../widgets/confirm", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../widgets/confirm")>();
  return { ...actual, confirm: vi.fn() };
});

const CLOSE_QUESTION = "Энэ хүснэгтийг хаах уу? Хадгалсан хувилбарууд устана.";
const LIMIT_TEXT = "Нээлттэй хүснэгт 20 байна. Нэгийг хаагаад дахин оролдоно уу.";
const CLOSE_REFUSAL = "Энэ хүснэгт олдсонгүй.";

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

// A refused write: the body's `detail` is the line the screen shows.
function refused(status: number, code: string, detail: string) {
  return {
    data: undefined,
    error: { form_errors: [], field_errors: {}, code, detail },
    response: { ok: false, status },
  };
}

// A promise that never settles: the request stays pending.
const NEVER = new Promise(() => {});

function tabsOf(count: number) {
  return Array.from({ length: count }, (_, index) => ({ id: index + 1, title: `Хүснэгт ${index + 1}` }));
}

// Shows the address the router is on, so a test can see where a write sent the viewer.
function Where() {
  const { pathname } = useLocation();
  return <p data-testid="where">{pathname}</p>;
}

function renderStrip(tabs: { id: number; title: string }[], currentId: number | null, maxTabs = 20) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[currentId === null ? "/assistant/workspace/" : `/assistant/workspace/${currentId}/`]}>
        <Routes>
          <Route
            path="*"
            element={
              <>
                <TabStrip tabs={tabs} currentId={currentId} maxTabs={maxTabs} />
                <Where />
              </>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("TabStrip", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
    vi.mocked(confirm).mockReset();
  });
  afterEach(() => cleanup());

  it("marks the current tab with aria-current and the violet top edge only on it", () => {
    const { container } = renderStrip(tabsOf(3), 2);
    const current = screen.getByRole("link", { name: "Хүснэгт 2" });
    expect(current.getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "Хүснэгт 1" }).hasAttribute("aria-current")).toBe(false);
    const edges = container.querySelectorAll(".border-t-violet-600");
    expect(edges).toHaveLength(1);
    expect(edges[0].contains(current)).toBe(true);
  });

  it("links each tab to its own workspace address", () => {
    renderStrip(tabsOf(2), 1);
    expect(screen.getByRole("link", { name: "Хүснэгт 2" }).getAttribute("href")).toBe("/assistant/workspace/2/");
  });

  it("shows no count below 15 tabs", () => {
    renderStrip(tabsOf(14), 1);
    expect(screen.queryByText("14 / 20")).toBeNull();
  });

  it("shows the count from 15 tabs on", () => {
    renderStrip(tabsOf(15), 1, 20);
    expect(screen.getByText("15 / 20")).toBeTruthy();
  });

  it("draws a close control for each tab and the new-tab button outside the strip", () => {
    renderStrip(tabsOf(2), 1);
    expect(screen.getByRole("button", { name: "Хаах: Хүснэгт 1" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Хаах: Хүснэгт 2" })).toBeTruthy();
    const newButton = screen.getByRole("button", { name: "Шинэ хүснэгт" });
    expect(screen.getByRole("navigation", { name: "Хүснэгтүүд" }).contains(newButton)).toBe(false);
  });

  it("closing asks first, and cancelling posts nothing", async () => {
    vi.mocked(confirm).mockResolvedValue(false);
    renderStrip(tabsOf(2), 1);
    fireEvent.click(screen.getByRole("button", { name: "Хаах: Хүснэгт 2" }));
    await waitFor(() => expect(confirm).toHaveBeenCalledWith(CLOSE_QUESTION, { ok: "Хаах" }));
    expect(h.post).not.toHaveBeenCalled();
  });

  it("closing another tab sends the current id and keeps the current tab", async () => {
    vi.mocked(confirm).mockResolvedValue(true);
    h.post.mockResolvedValue(ok({ text: "«Хүснэгт 1» хүснэгт хаагдлаа.", next_id: 2 }));
    renderStrip(tabsOf(2), 2);
    fireEvent.click(screen.getByRole("button", { name: "Хаах: Хүснэгт 1" }));
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    const [path, init] = h.post.mock.calls[0];
    expect(path).toBe("/api/v1/assistant/workspace/tabs/{pk}/close");
    expect(init.params.path.pk).toBe(1);
    expect(init.body).toEqual({ current: 2 });
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/assistant/workspace/2/"));
  });

  it("closing the current tab moves to the next_id the server names", async () => {
    vi.mocked(confirm).mockResolvedValue(true);
    h.post.mockResolvedValue(ok({ text: "«Хүснэгт 2» хүснэгт хаагдлаа.", next_id: 1 }));
    renderStrip(tabsOf(2), 2);
    fireEvent.click(screen.getByRole("button", { name: "Хаах: Хүснэгт 2" }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/assistant/workspace/1/"));
  });

  it("a refused close shows its line in the alert and keeps the tab", async () => {
    vi.mocked(confirm).mockResolvedValue(true);
    h.post.mockResolvedValue(refused(404, "not_found", CLOSE_REFUSAL));
    renderStrip(tabsOf(2), 2);
    fireEvent.click(screen.getByRole("button", { name: "Хаах: Хүснэгт 1" }));
    expect((await screen.findByRole("alert")).textContent).toBe(CLOSE_REFUSAL);
    expect(screen.getByRole("link", { name: "Хүснэгт 1" })).toBeTruthy();
    expect(screen.getByTestId("where").textContent).toBe("/assistant/workspace/2/");
  });

  it("Шинэ is disabled while the request is pending, so a double click makes one tab", async () => {
    h.post.mockReturnValue(NEVER);
    renderStrip(tabsOf(1), 1);
    const button = screen.getByRole("button", { name: "Шинэ хүснэгт" });
    fireEvent.click(button);
    await waitFor(() => expect(screen.getByRole("button", { name: "Шинэ хүснэгт" }).hasAttribute("disabled")).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: "Шинэ хүснэгт" }));
    expect(h.post).toHaveBeenCalledTimes(1);
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/assistant/workspace/tabs");
  });

  it("Шинэ opens the new tab", async () => {
    h.post.mockResolvedValue(ok({ id: 9, title: "Шинэ хүснэгт" }));
    renderStrip(tabsOf(1), 1);
    fireEvent.click(screen.getByRole("button", { name: "Шинэ хүснэгт" }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/assistant/workspace/9/"));
  });

  it("shows the limit text in an alert line under the strip", async () => {
    h.post.mockResolvedValue(refused(409, "limit", LIMIT_TEXT));
    renderStrip(tabsOf(1), 1);
    fireEvent.click(screen.getByRole("button", { name: "Шинэ хүснэгт" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(LIMIT_TEXT);
    expect(screen.getByTestId("where").textContent).toBe("/assistant/workspace/1/");
  });

  it("shows a generic line when a refusal carries no text", async () => {
    h.post.mockResolvedValue(refused(500, "", ""));
    renderStrip(tabsOf(1), 1);
    fireEvent.click(screen.getByRole("button", { name: "Шинэ хүснэгт" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Алдаа гарлаа. Дахин оролдоно уу.");
  });
});
