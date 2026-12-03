import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { WorkspaceChatOut } from "../../api/assistantWorkspace";
import { ChatHistory as BareChatHistory } from "./ChatHistory";

// The log with its question box: the box needs a query client (the ask and undo hooks), the tab id is 7.
function ChatHistory({ chat, expanded = false }: { chat: WorkspaceChatOut; expanded?: boolean }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return (
    <QueryClientProvider client={client}>
      <BareChatHistory chat={chat} tab={{ id: 7 }} expanded={expanded} onToggleExpanded={() => {}} />
    </QueryClientProvider>
  );
}

const CHAT = {
  can_undo: false,
  chips: [],
  messages: [
    { role: "user", text: "Хэлтсээр бүлэглэ" },
    { role: "assistant", text: "Бүлэглэлээ" },
  ],
  sql: "SELECT DEPT, COUNT(*) FROM EMP GROUP BY DEPT",
  verified: false,
  verify_id: null,
  version_count: 1,
};

describe("ChatHistory", () => {
  afterEach(() => cleanup());

  it("puts the user line on the right and the assistant line on the left, each with its spoken prefix", () => {
    const { container } = render(<ChatHistory chat={CHAT} />);
    const rows = screen.getByRole("log").children;
    expect(rows).toHaveLength(2);
    expect(rows[0].classList.contains("justify-end")).toBe(true);
    expect(rows[1].classList.contains("justify-start")).toBe(true);
    const prefixes = Array.from(container.querySelectorAll(".sr-only")).map((node) => node.textContent);
    expect(prefixes).toEqual(["Та: ", "Туслах: "]);
    expect(screen.getByText("Хэлтсээр бүлэглэ")).toBeTruthy();
    expect(screen.getByText("Бүлэглэлээ")).toBeTruthy();
  });

  it("the log has the id ws-chat-log that the dock CSS and the toggle's aria-controls point at", () => {
    render(<ChatHistory chat={CHAT} />);
    const log = screen.getByRole("log");
    expect(log.id).toBe("ws-chat-log");
    expect(document.getElementById("ws-chat-log")).toBe(log);
  });

  it("folds the SQL under Дэлгэрэнгүй and SQL харах, as pre text, when expanded", () => {
    const { container } = render(<ChatHistory chat={CHAT} expanded />);
    const outer = screen.getByText("Дэлгэрэнгүй").closest("details");
    expect(outer).not.toBeNull();
    expect(outer?.hasAttribute("open")).toBe(false);
    expect(screen.getByText("SQL харах")).toBeTruthy();
    expect(container.querySelector("pre")?.textContent).toBe(CHAT.sql);
  });

  it("test_sql_fold_only_when_expanded", () => {
    const { container, unmount } = render(<ChatHistory chat={CHAT} />);
    expect(screen.queryByText("Дэлгэрэнгүй")).toBeNull();
    expect(screen.queryByText("SQL харах")).toBeNull();
    expect(container.querySelector("pre")).toBeNull();
    unmount();

    render(<ChatHistory chat={CHAT} expanded />);
    expect(screen.getByText("Дэлгэрэнгүй")).toBeTruthy();
  });

  it("draws no SQL fold when the tab has no SQL", () => {
    render(<ChatHistory chat={{ ...CHAT, sql: "" }} expanded />);
    expect(screen.queryByText("Дэлгэрэнгүй")).toBeNull();
  });

  it("shows hostile line text as text, not markup", () => {
    const hostile = { ...CHAT, messages: [{ role: "user", text: "<img src=x onerror=alert(1)>" }], sql: "" };
    const { container } = render(<ChatHistory chat={hostile} />);
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });
});

// jsdom has no layout: the log's height is fixed at 300 and its scrollTop is kept in memory, so the scroll on mount can be read.
describe("ChatHistory log", () => {
  const scrolls = new WeakMap<Element, number>();
  const savedTop = Object.getOwnPropertyDescriptor(Element.prototype, "scrollTop");
  const savedHeight = Object.getOwnPropertyDescriptor(Element.prototype, "scrollHeight");

  beforeEach(() => {
    Object.defineProperty(Element.prototype, "scrollHeight", { configurable: true, get: () => 300 });
    Object.defineProperty(Element.prototype, "scrollTop", {
      configurable: true,
      get(this: Element) {
        return scrolls.get(this) ?? 0;
      },
      set(this: Element, value: number) {
        scrolls.set(this, value);
      },
    });
  });

  afterEach(() => {
    cleanup();
    if (savedTop) Object.defineProperty(Element.prototype, "scrollTop", savedTop);
    if (savedHeight) Object.defineProperty(Element.prototype, "scrollHeight", savedHeight);
  });

  it("is a bounded box that scrolls inside itself", () => {
    render(<ChatHistory chat={CHAT} />);
    const log = screen.getByRole("log");
    expect(log.classList.contains("overflow-y-auto")).toBe(true);
    expect(log.classList.contains("overscroll-contain")).toBe(true);
  });

  it("is max-h-24 collapsed and max-h-72 expanded", () => {
    const { unmount } = render(<ChatHistory chat={CHAT} />);
    expect(screen.getByRole("log").classList.contains("max-h-24")).toBe(true);
    expect(screen.getByRole("log").classList.contains("max-h-72")).toBe(false);
    unmount();

    render(<ChatHistory chat={CHAT} expanded />);
    expect(screen.getByRole("log").classList.contains("max-h-72")).toBe(true);
    expect(screen.getByRole("log").classList.contains("max-h-24")).toBe(false);
  });

  it("scrolls to the newest line on mount", () => {
    render(<ChatHistory chat={CHAT} />);
    expect((screen.getByRole("log") as HTMLElement).scrollTop).toBe(300);
  });

  it("scrolls to the newest line when expanded changes", () => {
    const client = new QueryClient();
    const tree = (expanded: boolean) => (
      <QueryClientProvider client={client}>
        <BareChatHistory chat={CHAT} tab={{ id: 7 }} expanded={expanded} onToggleExpanded={() => {}} />
      </QueryClientProvider>
    );
    const { rerender } = render(tree(false));
    const log = screen.getByRole("log") as HTMLElement;
    log.scrollTop = 0;
    rerender(tree(true));
    expect(log.scrollTop).toBe(300);
  });
});
