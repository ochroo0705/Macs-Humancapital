import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { SaveForm } from "./SaveForm";
import { isPorted } from "../../lib/ported";
import { cleared, specOf, type PaneSpec } from "./address";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

// The real rule, with a spy: a test can make one address count as not a React page.
vi.mock("../../lib/ported", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../lib/ported")>();
  return { ...actual, isPorted: vi.fn((path: string) => actual.isPorted(path)) };
});

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

// The saved table's page is a ported path in these tests, so the success goes through the router.
vi.mock("../../lib/ported", () => ({ isPorted: vi.fn(() => true) }));

const HOSTILE = "<img src=x onerror=alert(1)>";
const SAVE_NAME_TEXT = "Нэр оруулна уу.";
const SORTED_FILTERED = "sort=NAME%3Aasc&f=AGE%7Cgt%7C30&cols=ID%2CNAME&page=2";

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function refused(status: number, code: string, detail: string) {
  return { data: undefined, error: { form_errors: [], field_errors: {}, code, detail }, response: { ok: false, status } };
}

function Where() {
  const { pathname } = useLocation();
  return <p data-testid="where">{pathname}</p>;
}

function renderForm(title = "Жилийн тайлан", spec: PaneSpec = cleared()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/assistant/workspace/7/"]}>
        <Routes>
          <Route
            path="*"
            element={
              <>
                <SaveForm tab={{ id: 7, title }} spec={spec} />
                <Where />
              </>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function openForm() {
  fireEvent.click(screen.getByText("Тайланд хадгалах"));
}

function nameBox(): HTMLInputElement {
  return screen.getByRole("textbox", { name: "Нэр" }) as HTMLInputElement;
}

function submit() {
  fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));
}

describe("SaveForm", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
  });
  afterEach(() => cleanup());

  it("is the «Тайланд хадгалах» disclosure, prefilled with the title, shared by default", () => {
    const { container } = renderForm("Жилийн тайлан");
    const details = container.querySelector("details") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    openForm();
    expect(nameBox().value).toBe("Жилийн тайлан");
    expect(nameBox().maxLength).toBe(80);
    expect((screen.getByRole("radio", { name: "Хамтын" }) as HTMLInputElement).checked).toBe(true);
    expect((screen.getByRole("radio", { name: "Хувийн" }) as HTMLInputElement).checked).toBe(false);
    expect(screen.getByText("Харагдах байдал")).toBeTruthy();
  });

  it("saves the name, the visibility and the address of a sorted, filtered pane", async () => {
    h.post.mockResolvedValue(ok({ id: 41, name: "Жилийн тайлан", visibility: "private", visibility_label: "Хувийн" }));
    renderForm("Жилийн тайлан", specOf(SORTED_FILTERED));
    openForm();
    fireEvent.change(nameBox(), { target: { value: "Шинэ нэр" } });
    fireEvent.click(screen.getByRole("radio", { name: "Хувийн" }));
    submit();

    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    const [path, init] = h.post.mock.calls[0];
    expect(path).toBe("/api/v1/assistant/workspace/tabs/{pk}/save");
    expect(init.params.path.pk).toBe(7);
    expect(init.body).toEqual({
      name: "Шинэ нэр",
      visibility: "private",
      page: "0",
      sort: ["NAME:asc"],
      f: ["AGE|gt|30"],
      cols: ["ID,NAME"],
      group: null,
    });
  });

  it("sends an empty address as empty lists and no group", async () => {
    h.post.mockResolvedValue(ok({ id: 42, name: "A", visibility: "shared", visibility_label: "Хамтын" }));
    renderForm("A");
    openForm();
    submit();
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(h.post.mock.calls[0][1].body).toEqual({
      name: "A",
      visibility: "shared",
      page: "0",
      sort: [],
      f: [],
      cols: [],
      group: null,
    });
  });

  it("blocks a blank name with the Django line and posts nothing", () => {
    renderForm("Жилийн тайлан");
    openForm();
    fireEvent.change(nameBox(), { target: { value: "   " } });
    submit();
    expect(screen.getByRole("alert").textContent).toBe(SAVE_NAME_TEXT);
    expect(h.post).not.toHaveBeenCalled();
  });

  it("navigates to the saved table's page on success", async () => {
    h.post.mockResolvedValue(ok({ id: 41, name: "A", visibility: "shared", visibility_label: "Хамтын" }));
    renderForm("A");
    openForm();
    submit();
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/assistant/saved/41/"));
  });

  it("a saved table's page that is not a React page is logged and the form stays, with no full page load", async () => {
    h.post.mockResolvedValue(ok({ id: 41, name: "A", visibility: "shared", visibility_label: "Хамтын" }));
    const assign = vi.fn();
    const original = window.location;
    Object.defineProperty(window, "location", { value: { href: "", assign }, writable: true, configurable: true });
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    try {
      renderForm("A");
      openForm();
      vi.mocked(isPorted).mockReturnValueOnce(false);
      submit();
      await waitFor(() => expect(error).toHaveBeenCalledWith(expect.any(String), "/assistant/saved/41/"));
      expect(screen.getByTestId("where").textContent).not.toBe("/assistant/saved/41/");
      expect(assign).not.toHaveBeenCalled();
      expect(window.location.href).toBe("");
    } finally {
      error.mockRestore();
      Object.defineProperty(window, "location", { value: original, writable: true, configurable: true });
    }
  });

  it("shows the refusal's own line, and stays on the workspace", async () => {
    h.post.mockResolvedValue(refused(400, "bad_input", "Хүснэгт хоосон байна."));
    renderForm("A");
    openForm();
    submit();
    expect(await screen.findByText("Хүснэгт хоосон байна.")).toBeTruthy();
    expect(screen.getByTestId("where").textContent).toBe("/assistant/workspace/7/");
  });

  it("a double submit sends the save once", async () => {
    h.post.mockResolvedValue(ok({ id: 41, name: "A", visibility: "shared", visibility_label: "Хамтын" }));
    renderForm("A");
    openForm();
    const button = screen.getByRole("button", { name: "Хадгалах" });
    fireEvent.click(button);
    fireEvent.click(button);
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/assistant/saved/41/"));
    expect(h.post).toHaveBeenCalledTimes(1);
  });

  it("sends a non-empty group as the group name", async () => {
    h.post.mockResolvedValue(ok({ id: 43, name: "A", visibility: "shared", visibility_label: "Хамтын" }));
    renderForm("A", specOf("group=AGE&sort=NAME%3Adesc"));
    openForm();
    submit();
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(h.post.mock.calls[0][1].body).toMatchObject({ group: "AGE", sort: ["NAME:desc"] });
  });

  it("keeps a hostile name as text", () => {
    const { container } = renderForm(HOSTILE);
    openForm();
    expect(nameBox().value).toBe(HOSTILE);
    expect(container.querySelector("img")).toBeNull();
  });
});
