import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import type { AssistantSettingsForm } from "../../../api/adminAssistant";
import { AssistantSettingsPage } from "./AssistantSettingsPage";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../../api/client", () => ({
  api: {
    GET: (...args: unknown[]) => h.get(...args),
    POST: (...args: unknown[]) => h.post(...args),
  },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

function answer(status: number, data: unknown) {
  return {
    data: status < 300 ? data : undefined,
    error: status < 300 ? undefined : data,
    response: new Response(JSON.stringify(data), {
      status,
      headers: { "content-type": "application/json" },
    }),
  };
}

const SETTINGS: AssistantSettingsForm = {
  can_change: true,
  has_key: true,
  is_new: false,
  providers: [
    { value: "openai", label: "OpenAI", models: ["gpt-a", "gpt-b"] },
    { value: "", label: "—", models: [] },
  ],
  fields: [
    {
      name: "provider",
      label: "Нийлүүлэгч",
      kind: "choice",
      required: false,
      help: "Хоосон бол туслах унтарна.",
      choices: [
        ["", "—"],
        ["openai", "OpenAI"],
        ["proxy", "MACS AI"],
      ],
      value: "openai",
    },
    {
      name: "api_key",
      label: "API түлхүүр",
      kind: "password",
      required: false,
      help: "Түлхүүр хадгалагдсан. Солих бол шинийг бичнэ үү, хэвээр үлдээх бол хоосон орхино уу.",
      choices: [],
      value: "",
    },
    {
      name: "model",
      label: "Загвар",
      kind: "text",
      required: false,
      help: "Жагсаалтаас сонгоно уу, эсвэл өөр загварын нэрийг гараар бичнэ үү.",
      choices: [],
      value: "gpt-a",
    },
    {
      name: "timeout",
      label: "Хугацаа (сек)",
      kind: "number",
      required: true,
      help: "",
      choices: [],
      value: "20",
    },
    {
      name: "proxy_url",
      label: "Төв үйлчилгээний хаяг",
      kind: "text",
      required: false,
      help: "",
      choices: [],
      value: "https://ai.test",
    },
  ],
};

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AssistantSettingsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  h.get.mockReset();
  h.post.mockReset();
  h.get.mockResolvedValue(answer(200, SETTINGS));
});

afterEach(() => {
  cleanup();
});

describe("AssistantSettingsPage", () => {
  it("opens with the key box empty and the saved-key help from the API, and saves nothing", async () => {
    renderPage();
    const key = (await screen.findByLabelText(
      "API түлхүүр",
    )) as HTMLInputElement;
    expect(key.value).toBe("");
    expect(key.type).toBe("password");
    expect(screen.getByText(/Түлхүүр хадгалагдсан/)).toBeTruthy();
    expect(h.post).not.toHaveBeenCalled();
  });

  it("the connection test posts the typed values, saves nothing and shows the answer in the status line", async () => {
    h.post.mockResolvedValue(
      answer(200, { ok: true, message: "Холбогдлоо (12 мс)." }),
    );
    renderPage();
    fireEvent.change(await screen.findByLabelText("Загвар"), {
      target: { value: "gpt-b" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Холбоос шалгах" }));
    await waitFor(() =>
      expect(screen.getByRole("status").textContent).toContain("Холбогдлоо"),
    );
    expect(h.post).toHaveBeenCalledTimes(1);
    const [path, init] = h.post.mock.calls[0] as [
      string,
      { body: { values: Record<string, string> } },
    ];
    expect(path).toBe("/api/v1/admin-assistant/settings/test");
    expect(init.body.values.model).toBe("gpt-b");
  });

  it("a refused save keeps the typed values and shows the field error under its box", async () => {
    h.post.mockResolvedValue(
      answer(200, {
        ok: false,
        field_errors: { model: ["Загвар буруу."] },
        form_errors: [],
      }),
    );
    renderPage();
    const model = (await screen.findByLabelText("Загвар")) as HTMLInputElement;
    fireEvent.change(model, { target: { value: "x y" } });
    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));
    expect(await screen.findByText("Загвар буруу.")).toBeTruthy();
    expect(model.value).toBe("x y");
    expect(h.post.mock.calls[0][0]).toBe("/api/v1/admin-assistant/settings");
  });

  it("hides the proxy address for other providers, and shows it, saved, for the MACS AI provider", async () => {
    renderPage();
    await screen.findByLabelText("Загвар");
    expect(screen.queryByLabelText("Төв үйлчилгээний хаяг")).toBeNull();
    cleanup();

    h.get.mockResolvedValue(
      answer(200, {
        ...SETTINGS,
        fields: SETTINGS.fields.map((field) =>
          field.name === "provider" ? { ...field, value: "proxy" } : field,
        ),
      }),
    );
    h.post.mockResolvedValue(
      answer(200, { ok: true, field_errors: {}, form_errors: [], id: 1 }),
    );
    renderPage();
    const address = (await screen.findByLabelText(
      "Төв үйлчилгээний хаяг",
    )) as HTMLInputElement;
    expect(address.value).toBe("https://ai.test");
    fireEvent.change(address, { target: { value: "https://ai.example.mn" } });
    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    const [, init] = h.post.mock.calls[0] as [
      string,
      { body: { values: Record<string, string> } },
    ];
    expect(init.body.values.proxy_url).toBe("https://ai.example.mn");
  });

  it("a read-only user sees no Save button and no connection test", async () => {
    h.get.mockResolvedValue(answer(200, { ...SETTINGS, can_change: false }));
    renderPage();
    await screen.findByLabelText("Загвар");
    expect(screen.queryByRole("button", { name: "Хадгалах" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Холбоос шалгах" })).toBeNull();
  });
});
