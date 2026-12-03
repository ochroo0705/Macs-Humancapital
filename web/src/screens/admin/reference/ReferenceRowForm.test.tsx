import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ReferenceRowForm } from "./ReferenceRowForm";

const h = vi.hoisted(() => ({ post: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: { GET: vi.fn(), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

vi.mock("../../../api/me", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../../api/me")>()),
  retryMe: () => false,
}));

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function renderForm(props: Partial<Parameters<typeof ReferenceRowForm>[0]> = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onSaved = vi.fn();
  const onCancel = vi.fn();
  const onDirtyChange = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <ReferenceRowForm
        kind="departments"
        pk={1}
        initialName="Санхүү"
        initialActive={true}
        onSaved={onSaved}
        onCancel={onCancel}
        onDirtyChange={onDirtyChange}
        {...props}
      />
    </QueryClientProvider>,
  );
  return { onSaved, onCancel, onDirtyChange };
}

describe("ReferenceRowForm", () => {
  beforeEach(() => {
    h.post.mockReset();
    h.post.mockImplementation(async () => ok({ ok: true, id: 1, form_errors: [], field_errors: {} }));
  });

  afterEach(() => {
    cleanup();
  });

  it("trims the name, posts the edit, reports dirty and calls onSaved", async () => {
    const { onSaved, onDirtyChange } = renderForm();
    expect(onDirtyChange).toHaveBeenLastCalledWith(false);

    fireEvent.change(screen.getByLabelText("Нэр *"), { target: { value: "  Санхүү 2 " } });
    expect(onDirtyChange).toHaveBeenLastCalledWith(true);

    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/admin-reference/{kind}/{pk}");
    expect(h.post.mock.calls[0][1]).toMatchObject({
      params: { path: { kind: "departments", pk: 1 } },
      body: { name: "Санхүү 2", active: true },
    });
  });

  it("a blank name is refused on the client with no request", () => {
    const { onSaved } = renderForm({ initialName: "" });
    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));
    expect(h.post).not.toHaveBeenCalled();
    expect(onSaved).not.toHaveBeenCalled();
    expect(screen.getByText("Нэр хоосон байж болохгүй.")).toBeTruthy();
  });

  it("Болих calls onCancel and sends nothing", () => {
    const { onCancel } = renderForm();
    fireEvent.click(screen.getByRole("button", { name: "Болих" }));
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(h.post).not.toHaveBeenCalled();
  });
});
