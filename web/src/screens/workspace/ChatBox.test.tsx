import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { WorkspaceChatOut } from "../../api/assistantWorkspace";
import { ChatHistory } from "./ChatHistory";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

const HOSTILE = "<img src=x onerror=alert(1)>";
const PROVIDER_LINE = "Асуултад одоогоор хариулах боломжгүй байна. Дахин оролдоно уу.";
const CHAT_TOO_LONG = "Асуулт 500 тэмдэгтээс урт байна.";
const WORKING = "Боловсруулж байна…";
const ZERO_ROWS = "Энэ өөрчлөлтийн дараа нэг ч мөр үлдсэнгүй. Асуулт буруу ойлгогдсон байж магадгүй.";
const NETWORK = "Холбогдож чадсангүй. Дахин оролдоно уу.";
const VERIFIED = "Шалгагчид илгээлээ";
const PLACEHOLDER = "Жишээ нь: хэлтсээр бүлэглэ, нас нэм…";

const BASE: WorkspaceChatOut = {
  can_undo: false,
  chips: [],
  messages: [
    { role: "user", text: "Хэлтсээр бүлэглэ" },
    { role: "assistant", text: "Бүлэглэлээ" },
  ],
  sql: "",
  verified: false,
  verify_id: null,
  version_count: 1,
};

function answer(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function refused(status: number, code: string, detail: string) {
  return {
    data: undefined,
    error: { form_errors: [], field_errors: {}, code, detail },
    response: { ok: false, status },
  };
}

function askOut(chat: WorkspaceChatOut, extra: Record<string, boolean> = {}) {
  return answer({ chat, table_changed: false, title_changed: false, zero_rows: false, ...extra });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
}

type ChatOpts = { expanded?: boolean; onToggleExpanded?: () => void };

function tree(chat: WorkspaceChatOut, client: QueryClient, opts: ChatOpts = {}) {
  return (
    <QueryClientProvider client={client}>
      <ChatHistory
        chat={chat}
        tab={{ id: 7 }}
        expanded={opts.expanded ?? false}
        onToggleExpanded={opts.onToggleExpanded ?? (() => {})}
      />
    </QueryClientProvider>
  );
}

function renderChat(chat: WorkspaceChatOut = BASE, opts: ChatOpts = {}) {
  const client = newClient();
  const utils = render(tree(chat, client, opts));
  return {
    ...utils,
    rerenderChat: (next: WorkspaceChatOut, nextOpts: ChatOpts = opts) => utils.rerender(tree(next, client, nextOpts)),
  };
}

function input() {
  return screen.getByLabelText("Асуулт бичих") as HTMLInputElement;
}

function typeLine(text: string) {
  fireEvent.change(input(), { target: { value: text } });
}

function send() {
  fireEvent.click(screen.getByRole("button", { name: "Илгээх" }));
}

describe("ChatBox: the question box", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("has the Django placeholder, label, 500 character limit and is required", () => {
    renderChat();
    expect(input().placeholder).toBe(PLACEHOLDER);
    expect(input().maxLength).toBe(500);
    expect(input().required).toBe(true);
    expect(screen.getByRole("button", { name: "Илгээх" })).toBeTruthy();
  });

  it("send posts the typed line as q to the tab's ask route", async () => {
    h.post.mockReturnValue(new Promise(() => {}));
    renderChat();
    typeLine("Хэлтсээр бүлэглэ");
    send();
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    const [path, init] = h.post.mock.calls[0];
    expect(path).toBe("/api/v1/assistant/workspace/tabs/{pk}/ask");
    expect(init.params.path.pk).toBe(7);
    expect(init.body).toEqual({ q: "Хэлтсээр бүлэглэ" });
  });

  it("an empty or spaces-only line does not post", () => {
    renderChat();
    typeLine("   ");
    send();
    expect(h.post).not.toHaveBeenCalled();
  });

  it("a server refusal of a too long line shows its line in an alert and puts the text back", async () => {
    h.post.mockResolvedValue(refused(400, "bad_input", CHAT_TOO_LONG));
    renderChat();
    typeLine("Асуулт");
    send();
    expect((await screen.findByRole("alert")).textContent).toBe(CHAT_TOO_LONG);
    expect(input().value).toBe("Асуулт");
    expect(input().disabled).toBe(false);
  });

  it("the provider-off line shows, and the typed line comes back into the box", async () => {
    h.post.mockResolvedValue(refused(404, "provider_off", PROVIDER_LINE));
    renderChat();
    typeLine("Нас нэм");
    send();
    expect((await screen.findByRole("alert")).textContent).toBe(PROVIDER_LINE);
    expect(input().value).toBe("Нас нэм");
  });

  it("a failure with no text shows the generic line", async () => {
    h.post.mockResolvedValue(refused(500, "", ""));
    renderChat();
    typeLine("Нас нэм");
    send();
    expect((await screen.findByRole("alert")).textContent).toBe("Алдаа гарлаа. Дахин оролдоно уу.");
  });

  it("shows a hostile server line as text", async () => {
    h.post.mockResolvedValue(refused(400, "bad_input", HOSTILE));
    const { container } = renderChat();
    typeLine("Нас нэм");
    send();
    expect((await screen.findByRole("alert")).textContent).toBe(HOSTILE);
    expect(container.querySelector("img")).toBeNull();
  });

  it("shows the sent line and the working line while it runs, then the stored lines replace them", async () => {
    const ask = deferred<ReturnType<typeof askOut>>();
    h.post.mockReturnValue(ask.promise);
    const { rerenderChat } = renderChat();
    typeLine("Нас нэм");
    send();
    expect(screen.getByText("Нас нэм")).toBeTruthy();
    expect(screen.getByText(WORKING)).toBeTruthy();
    expect(input().disabled).toBe(true);
    expect(input().value).toBe("");
    expect((screen.getByRole("button", { name: "Илгээх" }) as HTMLButtonElement).disabled).toBe(true);

    const stored: WorkspaceChatOut = {
      ...BASE,
      messages: [
        ...BASE.messages,
        { role: "user", text: "Нас нэм" },
        { role: "assistant", text: "Нас нэмлээ" },
      ],
    };
    await act(async () => ask.resolve(askOut(stored)));
    await waitFor(() => expect(screen.queryByText(WORKING)).toBeNull());
    expect(input().disabled).toBe(false);
    rerenderChat(stored);
    expect(screen.getByText("Нас нэмлээ")).toBeTruthy();
    expect(screen.getAllByText("Нас нэм")).toHaveLength(1);
  });

  it("a waiting line that never answers is given up after 120 seconds: the line comes back and the page is usable", async () => {
    vi.useFakeTimers();
    h.post.mockReturnValue(new Promise(() => {}));
    renderChat();
    typeLine("Нас нэм");
    send();
    expect(input().disabled).toBe(true);
    act(() => {
      vi.advanceTimersByTime(120_000);
    });
    expect(screen.getByRole("alert").textContent).toBe(NETWORK);
    expect(input().disabled).toBe(false);
    expect(input().value).toBe("Нас нэм");
    expect(screen.queryByText(WORKING)).toBeNull();
  });

  it("zero rows after a refinement shows the caution line", async () => {
    h.post.mockResolvedValue(askOut(BASE, { zero_rows: true }));
    renderChat();
    typeLine("Зөвхөн Пүрэв");
    send();
    await waitFor(() => expect(screen.getByRole("status").textContent).toBe(ZERO_ROWS));
  });

  it("the caution names the undo when there is a version to go back to", async () => {
    const after: WorkspaceChatOut = { ...BASE, can_undo: true, version_count: 2 };
    h.post.mockResolvedValue(askOut(after, { zero_rows: true }));
    const { rerenderChat } = renderChat();
    typeLine("Зөвхөн Пүрэв");
    send();
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    // The page hands the answer's chat back through the tab cache, so the next render carries can_undo.
    await waitFor(() => expect(input().disabled).toBe(false));
    rerenderChat(after);
    expect(screen.getByRole("status").textContent).toBe(`${ZERO_ROWS} Өмнөх хүснэгтээ «Буцаах» товчоор сэргээнэ.`);
  });
});

describe("ChatBox: failures, waiting and the late answer", () => {
  beforeEach(() => {
    h.post.mockReset();
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("a second submit while a line is on its way sends it once", async () => {
    h.post.mockReturnValue(new Promise(() => {}));
    renderChat();
    typeLine("Нас нэм");
    const form = input().form as HTMLFormElement;
    fireEvent.submit(form);
    fireEvent.submit(form);
    await act(async () => {});
    expect(h.post).toHaveBeenCalledTimes(1);
  });

  it("a tab closed meanwhile shows its not-found line calmly and gives the line back", async () => {
    h.post.mockResolvedValue(refused(404, "not_found", "Хуудас олдсонгүй"));
    renderChat();
    typeLine("Нас нэм");
    send();
    expect((await screen.findByRole("alert")).textContent).toBe("Хуудас олдсонгүй");
    expect(input().value).toBe("Нас нэм");
  });

  it("a request that never got an answer shows the network line and gives the line back", async () => {
    h.post.mockRejectedValue(new TypeError("Failed to fetch"));
    renderChat();
    typeLine("Нас нэм");
    send();
    expect((await screen.findByRole("alert")).textContent).toBe(NETWORK);
    expect(input().value).toBe("Нас нэм");
  });

  it("a failed undo shows its line", async () => {
    h.post.mockResolvedValue(refused(400, "bad_input", "Буцаах боломжгүй."));
    renderChat({ ...BASE, can_undo: true, version_count: 2 });
    fireEvent.click(screen.getByRole("button", { name: "↶ Буцаах" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Буцаах боломжгүй.");
  });

  it("undo is disabled while a line is on its way", () => {
    h.post.mockReturnValue(new Promise(() => {}));
    renderChat({ ...BASE, can_undo: true, version_count: 2 });
    typeLine("Нас нэм");
    send();
    expect((screen.getByRole("button", { name: "↶ Буцаах" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("a hostile line in the log is shown as text", () => {
    h.post.mockReturnValue(new Promise(() => {}));
    const { container } = renderChat();
    typeLine(HOSTILE);
    send();
    expect(screen.getByText(HOSTILE)).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });

  it("a failed ask clears the caution from an earlier answer", async () => {
    h.post
      .mockResolvedValueOnce(askOut(BASE, { zero_rows: true }))
      .mockResolvedValueOnce(refused(400, "bad_input", "Алдаа"));
    renderChat();
    typeLine("Зөвхөн Пүрэв");
    send();
    await waitFor(() => expect(screen.getByRole("status")).toBeTruthy());
    typeLine("Дахин");
    send();
    await screen.findByRole("alert");
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("a late answer after the 120 s give-up clears the restored line", async () => {
    vi.useFakeTimers();
    const ask = deferred<ReturnType<typeof askOut>>();
    h.post.mockReturnValue(ask.promise);
    renderChat();
    typeLine("Нас нэм");
    send();
    act(() => {
      vi.advanceTimersByTime(120_000);
    });
    expect(input().value).toBe("Нас нэм");
    await act(async () => {
      ask.resolve(askOut({ ...BASE, messages: [...BASE.messages, { role: "user", text: "Нас нэм" }] }));
    });
    expect(input().value).toBe("");
    expect(input().disabled).toBe(false);
  });

  it("a late answer keeps what the viewer typed since the give-up", async () => {
    vi.useFakeTimers();
    const ask = deferred<ReturnType<typeof askOut>>();
    h.post.mockReturnValue(ask.promise);
    renderChat();
    typeLine("Нас нэм");
    send();
    act(() => {
      vi.advanceTimersByTime(120_000);
    });
    typeLine("Өөр асуулт");
    await act(async () => {
      ask.resolve(askOut(BASE));
    });
    expect(input().value).toBe("Өөр асуулт");
  });
});

describe("ChatBox: undo", () => {
  beforeEach(() => {
    h.post.mockReset();
  });
  afterEach(() => cleanup());

  it("is hidden with one version", () => {
    renderChat();
    expect(screen.queryByRole("button", { name: "↶ Буцаах" })).toBeNull();
  });

  it("with two versions it calls the undo route and its title names the version", async () => {
    h.post.mockReturnValue(new Promise(() => {}));
    renderChat({ ...BASE, can_undo: true, version_count: 2 });
    const undo = screen.getByRole("button", { name: "↶ Буцаах" });
    expect(undo.getAttribute("title")).toBe("Хувилбар 2. Өмнөх хувилбар руу буцна");
    fireEvent.click(undo);
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    const [path, init] = h.post.mock.calls[0];
    expect(path).toBe("/api/v1/assistant/workspace/tabs/{pk}/undo");
    expect(init.params.path.pk).toBe(7);
  });
});

describe("ChatBox: verify", () => {
  beforeEach(() => {
    h.post.mockReset();
  });
  afterEach(() => cleanup());

  it("is not drawn when the tab has no question to verify", () => {
    renderChat();
    expect(screen.queryByRole("button", { name: "Зөв гэж тэмдэглэх" })).toBeNull();
  });

  it("posts the question id once, then shows the done text", async () => {
    const verify = deferred<ReturnType<typeof answer>>();
    h.post.mockReturnValue(verify.promise);
    renderChat({ ...BASE, verify_id: 5 });
    const button = screen.getByRole("button", { name: "Зөв гэж тэмдэглэх" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(h.post).toHaveBeenCalledTimes(1);
    const [path, init] = h.post.mock.calls[0];
    expect(path).toBe("/api/v1/assistant/verify");
    expect(init.body).toEqual({ question_id: "5" });
    await act(async () => verify.resolve(answer({ ok: true })));
    await waitFor(() => expect(screen.getByText(VERIFIED)).toBeTruthy());
    expect(screen.queryByRole("button", { name: "Зөв гэж тэмдэглэх" })).toBeNull();
  });

  it("a verified answer shows the done text from the start", () => {
    renderChat({ ...BASE, verify_id: 5, verified: true });
    expect(screen.getByText(VERIFIED)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Зөв гэж тэмдэглэх" })).toBeNull();
  });

  it("a failed verify brings the button back", async () => {
    h.post.mockResolvedValue(refused(500, "", ""));
    renderChat({ ...BASE, verify_id: 5 });
    fireEvent.click(screen.getByRole("button", { name: "Зөв гэж тэмдэглэх" }));
    await waitFor(() =>
      expect((screen.getByRole("button", { name: "Зөв гэж тэмдэглэх" }) as HTMLButtonElement).disabled).toBe(false),
    );
  });
});

describe("ChatBox: chips and the history toggle", () => {
  const CHIPS = [
    { label: "Насаар бүлэглэх", text: "Хэлтсээр бүлэглэж, нас нэм" },
    { label: "Тоо харуулах", text: "Хэлтэс тус бүрийн тоог харуул" },
  ];

  function chipButton(label: string) {
    return within(screen.getByRole("list", { name: "Санал болгох асуулт" })).getByRole("button", {
      name: label,
    }) as HTMLButtonElement;
  }

  beforeEach(() => {
    h.post.mockReset();
  });
  afterEach(() => cleanup());

  it("test_chips_are_drawn_from_chat_chips_in_order", () => {
    renderChat({ ...BASE, chips: CHIPS });
    const list = screen.getByRole("list", { name: "Санал болгох асуулт" });
    expect(within(list).getAllByRole("button").map((b) => b.textContent)).toEqual(CHIPS.map((c) => c.label));
  });

  it("test_chip_click_sends_the_chip_text_as_the_line", async () => {
    h.post.mockReturnValue(new Promise(() => {}));
    renderChat({ ...BASE, chips: CHIPS });
    fireEvent.click(chipButton(CHIPS[0].label));
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    const [path, init] = h.post.mock.calls[0];
    expect(path).toBe("/api/v1/assistant/workspace/tabs/{pk}/ask");
    expect(init.params.path.pk).toBe(7);
    expect(init.body).toEqual({ q: CHIPS[0].text });
  });

  it("test_chip_click_shows_the_sent_line_and_the_working_line", () => {
    h.post.mockReturnValue(new Promise(() => {}));
    renderChat({ ...BASE, chips: CHIPS });
    fireEvent.click(chipButton(CHIPS[0].label));
    expect(screen.getByText(CHIPS[0].text)).toBeTruthy();
    expect(screen.getByText(WORKING)).toBeTruthy();
  });

  it("a chip click leaves the typed draft alone, and a failed chip puts nothing back into the box", async () => {
    h.post.mockResolvedValue(refused(400, "bad_input", CHAT_TOO_LONG));
    renderChat({ ...BASE, chips: CHIPS });
    typeLine("Драфт");
    fireEvent.click(chipButton(CHIPS[0].label));
    expect((await screen.findByRole("alert")).textContent).toBe(CHAT_TOO_LONG);
    expect(input().value).toBe("Драфт");
    expect(input().disabled).toBe(false);
  });

  it("test_chip_does_nothing_while_a_line_is_in_flight_and_is_disabled", async () => {
    h.post.mockReturnValue(new Promise(() => {}));
    renderChat({ ...BASE, chips: CHIPS });
    typeLine("Нас нэм");
    send();
    expect(chipButton(CHIPS[0].label).disabled).toBe(true);
    expect(chipButton(CHIPS[1].label).disabled).toBe(true);
    fireEvent.click(chipButton(CHIPS[0].label));
    await act(async () => {});
    expect(h.post).toHaveBeenCalledTimes(1);
  });

  it("test_an_empty_tab_shows_the_starters_and_no_history_toggle", () => {
    renderChat({ ...BASE, messages: [], chips: CHIPS });
    expect(chipButton(CHIPS[0].label)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Яриа/ })).toBeNull();
  });

  it("test_no_chips_no_undo_no_messages_draws_no_strip", () => {
    renderChat({ ...BASE, messages: [], chips: [] });
    expect(screen.queryByRole("list", { name: "Санал болгох асуулт" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Яриа/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "↶ Буцаах" })).toBeNull();
  });

  it("test_chips_follow_the_newest_chat_after_an_answer", () => {
    const { rerenderChat } = renderChat({ ...BASE, chips: CHIPS });
    const next = [{ label: "Нийлбэр", text: "Нийлбэрийг харуул" }];
    rerenderChat({ ...BASE, chips: next });
    expect(screen.queryByRole("button", { name: CHIPS[0].label })).toBeNull();
    expect(chipButton(next[0].label)).toBeTruthy();
  });

  it("test_toggle_calls_on_toggle_and_reports_aria_expanded", () => {
    const onToggle = vi.fn();
    const { rerenderChat } = renderChat(BASE, { expanded: false, onToggleExpanded: onToggle });
    const toggle = screen.getByRole("button", { name: "Яриа ▴" });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(toggle);
    expect(onToggle).toHaveBeenCalledTimes(1);
    rerenderChat(BASE, { expanded: true, onToggleExpanded: onToggle });
    expect(screen.getByRole("button", { name: "Яриа ▾" }).getAttribute("aria-expanded")).toBe("true");
  });

  it("the history toggle controls the chat log, which has the id ws-chat-log", () => {
    renderChat(BASE, { expanded: false });
    const toggle = screen.getByRole("button", { name: "Яриа ▴" });
    expect(toggle.getAttribute("aria-controls")).toBe("ws-chat-log");
    const target = document.getElementById("ws-chat-log");
    expect(target).not.toBeNull();
    expect(target?.getAttribute("role")).toBe("log");
  });

  it("test_chip_label_is_text_not_markup", () => {
    const { container } = renderChat({ ...BASE, chips: [{ label: HOSTILE, text: "Нас нэм" }] });
    expect(chipButton(HOSTILE).textContent).toBe(HOSTILE);
    expect(container.querySelector("img")).toBeNull();
  });
});
