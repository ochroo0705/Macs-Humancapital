import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import type { ExampleForm } from "../../../api/adminAssistant";
import { HelpExampleFormPage } from "./HelpExampleFormPage";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

function answer(status: number, data: unknown) {
  return {
    data: status < 300 ? data : undefined,
    error: status < 300 ? undefined : data,
    response: new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json" } }),
  };
}

// A new correction prefilled from question #4; the source field is hidden text.
const ADD_FORM: ExampleForm = {
  can_change: true,
  id: null,
  is_new: true,
  title: "Сурсан жишээ, тест",
  fields: [
    {
      name: "question",
      label: "Асуулт",
      kind: "textarea",
      required: true,
      help: "",
      choices: [],
      value: "Сайн уу?",
      readonly: false,
    },
    {
      name: "active",
      label: "Идэвхтэй",
      kind: "checkbox",
      required: false,
      help: "",
      choices: [],
      value: "true",
      readonly: false,
    },
    {
      name: "source",
      label: "Эх асуулт",
      kind: "text",
      required: false,
      help: "",
      choices: [],
      value: "4",
      readonly: false,
    },
  ],
  readonly: {
    asker_entries: "",
    changed_at: "",
    created_at: "",
    created_by: "",
    name_warning: "",
    source_id: 4,
    source_label: "Асуулт #4",
  },
};

function Probe() {
  const location = useLocation();
  return <div data-testid="loc">{location.pathname}</div>;
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/admin-app/help-examples/new/" element={<HelpExampleFormPage />} />
          <Route path="/admin-app/help-examples/:pk/" element={<HelpExampleFormPage />} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  h.get.mockReset();
  h.post.mockReset();
  h.get.mockResolvedValue(answer(200, ADD_FORM));
});

afterEach(() => {
  cleanup();
});

describe("HelpExampleFormPage", () => {
  it("passes ?source= to the load route, prefills the question and never shows the source box", async () => {
    renderAt("/admin-app/help-examples/new/?source=4");
    const question = (await screen.findByLabelText(/Асуулт/)) as HTMLTextAreaElement;
    expect(question.value).toBe("Сайн уу?");
    // The first GET may be the back link's home request; the form's own request is the one with query params.
    const formCall = h.get.mock.calls.find((call) => call[0] !== "/api/v1/admin-panel");
    const query = formCall?.[1] as { params: { query: Record<string, unknown> } };
    expect(query.params.query.source).toBe("4");
    expect(document.querySelector('[name="source"]')).toBeNull();
    expect(screen.getByText("Асуулт #4")).toBeTruthy();
  });

  it("a refused save keeps the typed values and shows the form error at the top", async () => {
    h.post.mockResolvedValue(
      answer(200, {
        ok: false,
        field_errors: {},
        form_errors: ["Ижил асуулт аль хэдийн бүртгэгдсэн."],
        id: null,
        warning: "",
      }),
    );
    renderAt("/admin-app/help-examples/new/?source=4");
    const question = (await screen.findByLabelText(/Асуулт/)) as HTMLTextAreaElement;
    fireEvent.change(question, { target: { value: "Өөр асуулт" } });
    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));
    expect(await screen.findByText("Ижил асуулт аль хэдийн бүртгэгдсэн.")).toBeTruthy();
    expect(question.value).toBe("Өөр асуулт");
    const body = (h.post.mock.calls[0][1] as { body: { pk: number | null; values: Record<string, unknown> } }).body;
    expect(body.pk).toBeNull();
    expect(body.values.source).toBe("4");
  });

  it("a saved add opens the new row and shows the name warning there", async () => {
    const warning = "⚠ Нэр байж магадгүй: «Бат»";
    h.post.mockResolvedValue(answer(200, { ok: true, id: 9, field_errors: {}, form_errors: [], warning }));
    h.get.mockImplementation(async (_path: string, init?: { params: { query: Record<string, unknown> } }) => {
      if (init?.params.query.pk === 9) return answer(200, { ...ADD_FORM, id: 9, is_new: false });
      return answer(200, ADD_FORM);
    });
    renderAt("/admin-app/help-examples/new/?source=4");
    await screen.findByLabelText(/Асуулт/);
    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));
    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/admin-app/help-examples/9/"));
    expect(await screen.findByText(warning)).toBeTruthy();
  });

  it("a read-only user sees no Save button", async () => {
    h.get.mockResolvedValue(answer(200, { ...ADD_FORM, can_change: false }));
    renderAt("/admin-app/help-examples/new/?source=4");
    await screen.findByText("Асуулт #4");
    expect(screen.queryByRole("button", { name: "Хадгалах" })).toBeNull();
  });
});
