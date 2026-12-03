// Thread: the assistant panel's conversation. Each question is text (right-aligned); each answer slot shows the waiting
// line, the failure line with «Дахин асуух», the retried line, the answer card, or (after a reload) the unanswered line.
// The Mongolian texts are copied from palette.js (ASK_WAIT, ASK_FAIL, RETRIED_HTML, RETRY_TEXT, UNANSWERED).
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import type { AssistantCard, AssistantPickBody } from "../../api/assistant";
import { PalettePopupsContext, type PalettePopupsApi } from "../palette/PalettePopups";
import type { ThreadItem } from "./threadStore";
import { Thread } from "./Thread";

// An SQL answer's hand-off button uses the hook, which needs no query client here: a stub stands in for it.
vi.mock("../../api/assistantWorkspace", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api/assistantWorkspace")>()),
  useOpenFromQuestion: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));

afterEach(() => {
  cleanup();
});

const WAIT = "Хариулт хайж байна…";
const FAIL = "Хариулт авч чадсангүй. Дахин оролдоно уу.";
const RETRIED = "Дахин асуулаа.";
const RETRY = "Дахин асуух";
const UNANSWERED = "Хариулт ирсэнгүй.";

const PICK: AssistantPickBody = {
  query: "",
  param: "employee",
  id: 3,
  rest: [],
  want: "list",
  chart_kind: "",
  chart_by: "",
};

// A full card with every field empty; a test overrides only what it draws.
function makeCard(overrides: Partial<AssistantCard> = {}): AssistantCard {
  return {
    kind: "message",
    question_id: 0,
    context: null,
    headline: "",
    lead: "",
    lines: [],
    note: "",
    chips: [],
    people: [],
    people_more: false,
    links: [],
    choices: [],
    not_applied: [],
    sql: null,
    workspace_ok: false,
    can_verify: false,
    people_heading: "",
    hint: "",
    ask_note: "",
    ask_more: "",
    open_parts: [],
    more_note: "",
    ...overrides,
  };
}

function item(id: string, q: string, card: AssistantCard | null = null, extra: Partial<ThreadItem> = {}): ThreadItem {
  return { id, q, card, at: 1, ...extra };
}

type Props = Parameters<typeof Thread>[0];

function renderThread(overrides: Partial<Props> = {}) {
  const popups: PalettePopupsApi = { open: vi.fn() };
  const props: Props = {
    items: [],
    pendingIds: new Set(),
    failedIds: new Set(),
    busyIds: new Set(),
    verified: new Set(),
    onFollow: vi.fn(),
    onRetry: vi.fn(),
    onVerify: vi.fn(),
    onNavigate: vi.fn(),
    ...overrides,
  };
  const utils = render(
    <MemoryRouter>
      <PalettePopupsContext.Provider value={popups}>
        <Thread {...props} />
      </PalettePopupsContext.Provider>
    </MemoryRouter>,
  );
  return { ...utils, props };
}

describe("Thread states", () => {
  it("a waiting question shows the waiting line and no button", () => {
    renderThread({ items: [item("a", "Кто?")], pendingIds: new Set(["a"]) });
    expect(screen.getByText(WAIT)).toBeTruthy();
    expect(screen.queryByRole("button", { name: RETRY })).toBeNull();
  });

  it("a failed question shows the failure line and «Дахин асуух», which calls onRetry with the item id", () => {
    const { props } = renderThread({ items: [item("a", "Кто?")], failedIds: new Set(["a"]) });
    expect(screen.getByText(FAIL)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: RETRY }));
    expect(props.onRetry).toHaveBeenCalledWith("a");
  });

  it("a retried question shows «Дахин асуулаа.», no retry button, and is not an answer", () => {
    const { container } = renderThread({ items: [item("a", "Кто?", null, { retried: true })] });
    expect(screen.getByText(RETRIED)).toBeTruthy();
    expect(screen.queryByRole("button", { name: RETRY })).toBeNull();
    expect(container.querySelector("[data-answered]")).toBeNull();
  });

  it("an answered question draws its answer card", () => {
    const { container } = renderThread({
      items: [item("a", "Сайн уу", makeCard({ kind: "message", headline: "Сайн байна уу." }))],
    });
    expect(screen.getByText("Сайн байна уу.")).toBeTruthy();
    expect(container.querySelector("[data-assistant-answer]")).not.toBeNull();
  });

  it("a stored question with no answer after a reload shows «Хариулт ирсэнгүй.» and «Дахин асуух»", () => {
    const { props } = renderThread({ items: [item("a", "Кто?")] });
    expect(screen.getByText(UNANSWERED)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: RETRY }));
    expect(props.onRetry).toHaveBeenCalledWith("a");
  });

  it("an unanswered follow-up whose pick is invalid shows plain «Хариулт ирсэнгүй.» with no retry button", () => {
    const { container } = renderThread({ items: [item("a", "Сонголт", null, { followed: true })] });
    expect(screen.getByText(UNANSWERED)).toBeTruthy();
    expect(screen.queryByRole("button", { name: RETRY })).toBeNull();
    expect(container.querySelector("[data-assistant-retry]")).toBeNull();
  });

  it("an unanswered follow-up with a valid pick keeps «Дахин асуух», which retries it", () => {
    const { props } = renderThread({ items: [item("a", "Сонголт", null, { followed: true, pick: PICK })] });
    fireEvent.click(screen.getByRole("button", { name: RETRY }));
    expect(props.onRetry).toHaveBeenCalledWith("a");
  });
});

describe("Thread follow-ups, verify and hand-off", () => {
  it("a follow click passes the choice and the item id", () => {
    const card = makeCard({
      kind: "table",
      headline: "Ажилтнууд",
      choices: [{ name: "Бүгд", pick: PICK }],
    });
    const { props } = renderThread({ items: [item("a", "Жагсаалт", card)] });
    fireEvent.click(screen.getByRole("button", { name: "Бүгд" }));
    expect(props.onFollow).toHaveBeenCalledWith({ name: "Бүгд", pick: PICK }, "a");
  });

  it("the follow buttons of an answer are disabled while that answer is busy, and not the others", () => {
    const card = makeCard({ kind: "table", headline: "Ажилтнууд", choices: [{ name: "Бүгд", pick: PICK }] });
    renderThread({
      items: [item("a", "Нэг", card), item("b", "Хоёр", card)],
      busyIds: new Set(["a"]),
    });
    const buttons = screen.getAllByRole("button", { name: "Бүгд" }) as HTMLButtonElement[];
    expect(buttons[0].disabled).toBe(true);
    expect(buttons[1].disabled).toBe(false);
  });

  it("verified is true only for a card with a question id that is in the verified set", () => {
    const sql = { caution: "", columns: [], rows: [], salary: false, shown: 0, sql: "", total: 0 };
    const card = makeCard({ kind: "sql", headline: "Тайлан", sql, question_id: 5, can_verify: true });
    const { unmount } = renderThread({ items: [item("a", "Тайлан", card)], verified: new Set([5]) });
    expect(screen.getByText("Шалгагчид илгээлээ")).toBeTruthy();
    unmount();
    cleanup();

    const again = renderThread({ items: [item("b", "Тайлан", card)], verified: new Set([9]) });
    expect(screen.queryByText("Шалгагчид илгээлээ")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Зөв гэж тэмдэглэх" }));
    expect(again.props.onVerify).toHaveBeenCalledWith(5);
  });

  it("the hand-off button of an SQL answer is drawn in its card", () => {
    const sql = { caution: "", columns: [], rows: [], salary: false, shown: 0, sql: "", total: 0 };
    const card = makeCard({ kind: "sql", headline: "Тайлан", sql, question_id: 9, workspace_ok: true });
    renderThread({ items: [item("a", "Тайлан", card)] });
    expect(screen.getByRole("button", { name: "Хүснэгт болгон нээх →" })).toBeTruthy();
  });
});

describe("Thread rendering", () => {
  it("the question is text: a hostile question draws no image", () => {
    const hostile = '<img src="x" onerror="window.__hit = true">';
    const { container } = renderThread({ items: [item("a", hostile)], pendingIds: new Set(["a"]) });
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("[data-assistant-question]")?.textContent).toBe(hostile);
  });

  it("the list is an ul of li items, one per question", () => {
    const { container } = renderThread({ items: [item("a", "Нэг"), item("b", "Хоёр")], pendingIds: new Set(["a"]) });
    const list = container.querySelector("ul[data-assistant-thread]");
    expect(list).not.toBeNull();
    expect(list?.querySelectorAll(":scope > li[data-assistant-item]").length).toBe(2);
  });

  it("no items renders nothing", () => {
    const { container } = renderThread({ items: [] });
    expect(container.innerHTML).toBe("");
  });
});

describe("Thread failed follow-up without a pick", () => {
  it("a failed follow-up with no usable pick shows the failure text and no retry button", () => {
    const { container } = renderThread({ items: [item("a", "Сонголт", null, { followed: true })], failedIds: new Set(["a"]) });
    expect(screen.getByText(FAIL)).toBeTruthy();
    expect(screen.queryByRole("button", { name: RETRY })).toBeNull();
    expect(container.querySelector("[data-assistant-retry]")).toBeNull();
  });
});
