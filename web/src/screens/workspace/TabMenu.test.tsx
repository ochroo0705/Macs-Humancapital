import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { TabMenu } from "./TabMenu";
import { confirm } from "../../widgets/confirm";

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

const HOSTILE = "<img src=x onerror=alert(1)>";
const EMPTY_TITLE_TEXT = "Хүснэгтийн гарчгийг бичнэ үү.";
const CLOSE_QUESTION = "Энэ хүснэгтийг хаах уу? Хадгалсан хувилбарууд устана.";

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function refused(status: number, code: string, detail: string) {
  return {
    data: undefined,
    error: { form_errors: [], field_errors: {}, code, detail },
    response: { ok: false, status },
  };
}

function Where() {
  const { pathname } = useLocation();
  return <p data-testid="where">{pathname}</p>;
}

function renderMenu(title: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/assistant/workspace/7/"]}>
        <Routes>
          <Route
            path="*"
            element={
              <>
                <TabMenu tab={{ id: 7, title }} />
                <Where />
              </>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function openMenu() {
  fireEvent.click(screen.getByText("Үйлдэл ▾"));
}

describe("TabMenu", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
    vi.mocked(confirm).mockReset();
  });
  afterEach(() => cleanup());

  it("is closed at first and opens on the summary click", () => {
    const { container } = renderMenu("Эхний");
    const details = container.querySelector("details") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    openMenu();
    expect(details.open).toBe(true);
    expect(screen.getByLabelText("Нэр өөрчлөх")).toBeTruthy();
  });

  it("closes on Escape", () => {
    const { container } = renderMenu("Эхний");
    openMenu();
    const details = container.querySelector("details") as HTMLDetailsElement;
    fireEvent.keyDown(details, { key: "Escape" });
    expect(details.open).toBe(false);
  });

  it("rename sends the trimmed title, with the path and the tab id", async () => {
    h.post.mockReturnValue(new Promise(() => {}));
    renderMenu("Эхний");
    openMenu();
    const input = screen.getByLabelText("Нэр өөрчлөх") as HTMLInputElement;
    expect(input.maxLength).toBe(80);
    expect(input.required).toBe(true);
    fireEvent.change(input, { target: { value: "  Шинэ нэр  " } });
    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    const [path, init] = h.post.mock.calls[0];
    expect(path).toBe("/api/v1/assistant/workspace/tabs/{pk}/rename");
    expect(init.params.path.pk).toBe(7);
    expect(init.body).toEqual({ title: "Шинэ нэр" });
  });

  it("a blank rename shows the Django text and posts nothing", async () => {
    renderMenu("Эхний");
    openMenu();
    fireEvent.change(screen.getByLabelText("Нэр өөрчлөх"), { target: { value: "   " } });
    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));
    expect((await screen.findByRole("alert")).textContent).toBe(EMPTY_TITLE_TEXT);
    expect(h.post).not.toHaveBeenCalled();
  });

  it("a refused rename shows the server's line", async () => {
    h.post.mockResolvedValue(refused(400, "bad_input", EMPTY_TITLE_TEXT));
    renderMenu("Эхний");
    openMenu();
    fireEvent.change(screen.getByLabelText("Нэр өөрчлөх"), { target: { value: "Нэр" } });
    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));
    expect((await screen.findByRole("alert")).textContent).toBe(EMPTY_TITLE_TEXT);
  });

  it("shows a hostile title as text in the rename box", () => {
    const { container } = renderMenu(HOSTILE);
    openMenu();
    expect((screen.getByLabelText("Нэр өөрчлөх") as HTMLInputElement).value).toBe(HOSTILE);
    expect(container.querySelector("img")).toBeNull();
  });

  it("the close item asks first, and cancelling posts nothing", async () => {
    vi.mocked(confirm).mockResolvedValue(false);
    renderMenu("Эхний");
    openMenu();
    fireEvent.click(screen.getByRole("button", { name: "Хүснэгтийг хаах" }));
    await waitFor(() => expect(confirm).toHaveBeenCalledWith(CLOSE_QUESTION, { ok: "Хаах" }));
    expect(h.post).not.toHaveBeenCalled();
  });

  it("closing the open tab sends it as current and moves to next_id", async () => {
    vi.mocked(confirm).mockResolvedValue(true);
    h.post.mockResolvedValue(ok({ text: "«Эхний» хүснэгт хаагдлаа.", next_id: 3 }));
    renderMenu("Эхний");
    openMenu();
    fireEvent.click(screen.getByRole("button", { name: "Хүснэгтийг хаах" }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/assistant/workspace/3/"));
    const [path, init] = h.post.mock.calls[0];
    expect(path).toBe("/api/v1/assistant/workspace/tabs/{pk}/close");
    expect(init.params.path.pk).toBe(7);
    expect(init.body).toEqual({ current: 7 });
  });
});
