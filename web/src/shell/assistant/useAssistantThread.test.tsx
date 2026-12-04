import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { askAssistant, pickAssistant, verifyAssistant, type AssistantCard, type AssistantPickBody } from "../../api/assistant";
import { useAssistantThread } from "./useAssistantThread";

vi.mock("../../api/assistant", () => ({
  askAssistant: vi.fn(),
  pickAssistant: vi.fn(),
  verifyAssistant: vi.fn(),
}));

const askMock = vi.mocked(askAssistant);
const pickMock = vi.mocked(pickAssistant);
const verifyMock = vi.mocked(verifyAssistant);

function makeCard(overrides: Partial<AssistantCard> = {}): AssistantCard {
  return {
    ask_more: "",
    ask_note: "",
    can_verify: false,
    lead: "",
    chips: [],
    choices: [],
    context: null,
    headline: "Тест",
    hint: "",
    kind: "text",
    lines: ["Нэг мөр"],
    links: [],
    more_note: "",
    not_applied: [],
    note: "",
    open_parts: [],
    people: [],
    people_heading: "",
    people_more: false,
    question_id: 7,
    sql: null,
    workspace_ok: true,
    ...overrides,
  };
}

const PICK: AssistantPickBody = {
  chart_by: "",
  chart_kind: "bar",
  id: 3,
  param: "dept",
  query: "a=1",
  rest: [["b", "2"]],
  want: "count",
};

// An in-memory Storage. The spy on setItem lets a test see whether anything was written.
function memoryStorage() {
  const data = new Map<string, string>();
  const setItem = vi.fn((key: string, value: string) => {
    data.set(key, value);
  });
  const storage = {
    getItem: (key: string) => data.get(key) ?? null,
    setItem,
    removeItem: (key: string) => {
      data.delete(key);
    },
    clear: () => data.clear(),
    key: () => null,
    get length() {
      return data.size;
    },
  };
  return { storage: storage as unknown as Storage, data, setItem };
}

// A promise the test settles by hand.
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function setup(storage: Storage | null = memoryStorage().storage, userId = "u1") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const hook = renderHook(({ id, store }: { id: string; store: Storage | null }) => useAssistantThread(id, store), {
    wrapper,
    initialProps: { id: userId, store: storage },
  });
  return { ...hook, client };
}

beforeEach(() => {
  askMock.mockReset();
  pickMock.mockReset();
  verifyMock.mockReset();
});

describe("useAssistantThread: ask", () => {
  it("adds a pending item at once and resolves it with the card", async () => {
    const answer = deferred<AssistantCard>();
    askMock.mockReturnValueOnce(answer.promise);
    const { result, client } = setup();

    act(() => result.current.ask("Сайн уу"));

    expect(result.current.items).toHaveLength(1);
    expect(result.current.items[0].q).toBe("Сайн уу");
    expect(result.current.items[0].card).toBeNull();
    expect(result.current.pendingIds.has(result.current.items[0].id)).toBe(true);
    expect(askMock).toHaveBeenCalledWith(client, "Сайн уу", null, expect.any(AbortSignal));

    const card = makeCard({ headline: "Хариу" });
    await act(async () => answer.resolve(card));

    expect(result.current.items[0].card).toEqual(card);
    expect(result.current.pendingIds.size).toBe(0);
  });

  it("sends the context of the newest answered item as prev", async () => {
    askMock.mockResolvedValueOnce(makeCard({ context: "dept=5" }));
    askMock.mockResolvedValueOnce(makeCard());
    const { result } = setup();

    await act(async () => result.current.ask("Эхний"));
    await act(async () => result.current.ask("Хоёр"));

    expect(askMock.mock.calls[1][2]).toBe("dept=5");
  });

  it("turns an error into a failed item with no card", async () => {
    askMock.mockRejectedValueOnce(new Error("boom"));
    const { result } = setup();

    await act(async () => result.current.ask("Асуулт"));

    const id = result.current.items[0].id;
    expect(result.current.items[0].card).toBeNull();
    expect(result.current.failedIds.has(id)).toBe(true);
    expect(result.current.pendingIds.size).toBe(0);
  });

  it("invalidates the meta query when the answer is assistant_off", async () => {
    askMock.mockRejectedValueOnce(Object.assign(new Error("off"), { code: "assistant_off", status: 404 }));
    const { result, client } = setup();
    const spy = vi.spyOn(client, "invalidateQueries");

    await act(async () => result.current.ask("Асуулт"));

    expect(spy).toHaveBeenCalledWith({ queryKey: ["meta"] });
    expect(result.current.failedIds.size).toBe(1);
  });

  it("keeps two questions in flight, each filling its own item", async () => {
    const first = deferred<AssistantCard>();
    const second = deferred<AssistantCard>();
    askMock.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
    const { result } = setup();

    act(() => result.current.ask("Нэг"));
    act(() => result.current.ask("Хоёр"));
    expect(result.current.pendingIds.size).toBe(2);

    await act(async () => second.resolve(makeCard({ headline: "Хоёрын хариу" })));
    await act(async () => first.resolve(makeCard({ headline: "Нэгийн хариу" })));

    expect(result.current.items[0].card?.headline).toBe("Нэгийн хариу");
    expect(result.current.items[1].card?.headline).toBe("Хоёрын хариу");
  });

  it("writes nothing after unmount when a late answer arrives", async () => {
    const answer = deferred<AssistantCard>();
    askMock.mockReturnValueOnce(answer.promise);
    const { storage, setItem } = memoryStorage();
    const { result, unmount } = setup(storage);

    act(() => result.current.ask("Асуулт"));
    const writesBefore = setItem.mock.calls.length;
    unmount();

    await act(async () => answer.resolve(makeCard()));

    expect(setItem.mock.calls.length).toBe(writesBefore);
    expect(askMock.mock.calls[0][3]).toBeInstanceOf(AbortSignal);
    expect((askMock.mock.calls[0][3] as AbortSignal).aborted).toBe(true);
  });
});

describe("useAssistantThread: follow and retry", () => {
  it("adds a pending item named after the label, stores the pick and calls pickAssistant", async () => {
    pickMock.mockResolvedValueOnce(makeCard());
    const { result, client } = setup();

    await act(async () => result.current.follow("Жил бүр", PICK));

    expect(result.current.items[0].q).toBe("Жил бүр");
    expect(result.current.items[0].pick).toEqual(PICK);
    expect(pickMock).toHaveBeenCalledWith(client, PICK, expect.any(AbortSignal));
  });

  it("marks busy the answer whose choice was followed while the follow is in flight", async () => {
    const origin = makeCard({ question_id: 9, choices: [{ name: "Жил бүр", pick: PICK }] });
    askMock.mockResolvedValueOnce(origin);
    const pending = deferred<AssistantCard>();
    pickMock.mockReturnValueOnce(pending.promise);
    const { result } = setup();

    await act(async () => result.current.ask("Асуулт"));
    const originId = result.current.items[0].id;
    act(() => result.current.follow("Жил бүр", PICK));

    expect(result.current.busyIds.has(originId)).toBe(true);

    await act(async () => pending.resolve(makeCard()));
    expect(result.current.busyIds.has(originId)).toBe(false);
  });

  it("retries a typed question with the current prev and marks the old item retried", async () => {
    askMock.mockResolvedValueOnce(makeCard({ context: "x=1" }));
    askMock.mockRejectedValueOnce(new Error("boom"));
    askMock.mockResolvedValueOnce(makeCard({ headline: "Дахин" }));
    const { result } = setup();

    await act(async () => result.current.ask("Эхний"));
    await act(async () => result.current.ask("Хоёр"));
    const failedId = result.current.items[1].id;

    await act(async () => result.current.retry(failedId));

    expect(result.current.items[1].retried).toBe(true);
    expect(result.current.items).toHaveLength(3);
    expect(result.current.items[2].q).toBe("Хоёр");
    expect(result.current.items[2].card?.headline).toBe("Дахин");
    expect(askMock.mock.calls[2][1]).toBe("Хоёр");
    expect(askMock.mock.calls[2][2]).toBe("x=1");
  });

  it("retries a follow-up by sending the same pick again", async () => {
    pickMock.mockRejectedValueOnce(new Error("boom"));
    pickMock.mockResolvedValueOnce(makeCard({ headline: "Дахин" }));
    const { result, client } = setup();

    await act(async () => result.current.follow("Жил бүр", PICK));
    const failedId = result.current.items[0].id;

    await act(async () => result.current.retry(failedId));

    expect(pickMock).toHaveBeenCalledTimes(2);
    expect(pickMock.mock.calls[1]).toEqual([client, PICK, expect.any(AbortSignal)]);
    expect(result.current.items[1].pick).toEqual(PICK);
    expect(result.current.items[1].card?.headline).toBe("Дахин");
  });
});

describe("useAssistantThread: verify", () => {
  it("sends nothing for a second call while the first is in flight", async () => {
    askMock.mockResolvedValueOnce(makeCard({ question_id: 7 }));
    const pending = deferred<boolean>();
    verifyMock.mockReturnValueOnce(pending.promise);
    const { result, client } = setup();

    await act(async () => result.current.ask("Асуулт"));
    act(() => {
      void result.current.verify(7);
      void result.current.verify(7);
    });

    expect(verifyMock).toHaveBeenCalledTimes(1);
    expect(verifyMock).toHaveBeenCalledWith(client, 7);

    await act(async () => pending.resolve(true));
  });

  it("adds the id to verified on ok, and it stays after a re-render with the same props", async () => {
    askMock.mockResolvedValueOnce(makeCard({ question_id: 7 }));
    verifyMock.mockResolvedValueOnce(true);
    const { storage } = memoryStorage();
    const { result, rerender } = setup(storage);

    await act(async () => result.current.ask("Асуулт"));
    await act(async () => result.current.verify(7));

    expect(result.current.verified.has(7)).toBe(true);
    rerender({ id: "u1", store: storage });
    expect(result.current.verified.has(7)).toBe(true);
  });

  it("clears busy and does not add to verified when ok is false", async () => {
    askMock.mockResolvedValueOnce(makeCard({ question_id: 7 }));
    verifyMock.mockResolvedValueOnce(false);
    const { result } = setup();

    await act(async () => result.current.ask("Асуулт"));
    const ownerId = result.current.items[0].id;
    await act(async () => result.current.verify(7));

    expect(result.current.verified.has(7)).toBe(false);
    expect(result.current.busyIds.has(ownerId)).toBe(false);
  });

  it("marks the owning item busy while verify is in flight", async () => {
    askMock.mockResolvedValueOnce(makeCard({ question_id: 7 }));
    const pending = deferred<boolean>();
    verifyMock.mockReturnValueOnce(pending.promise);
    const { result } = setup();

    await act(async () => result.current.ask("Асуулт"));
    const ownerId = result.current.items[0].id;
    act(() => {
      void result.current.verify(7);
    });
    expect(result.current.busyIds.has(ownerId)).toBe(true);

    await act(async () => pending.resolve(true));
    expect(result.current.busyIds.has(ownerId)).toBe(false);
  });

  it("clears busy and does not add to verified when verify rejects", async () => {
    askMock.mockResolvedValueOnce(makeCard({ question_id: 7 }));
    verifyMock.mockRejectedValueOnce(new Error("boom"));
    const { result } = setup();

    await act(async () => result.current.ask("Асуулт"));
    const ownerId = result.current.items[0].id;
    await act(async () => result.current.verify(7));

    expect(result.current.verified.has(7)).toBe(false);
    expect(result.current.busyIds.has(ownerId)).toBe(false);
  });
});

describe("useAssistantThread: clear and storage", () => {
  it("clear empties the thread, the storage and the state", async () => {
    askMock.mockResolvedValueOnce(makeCard({ question_id: 7 }));
    verifyMock.mockResolvedValueOnce(true);
    const { storage, data } = memoryStorage();
    const { result } = setup(storage);

    await act(async () => result.current.ask("Асуулт"));
    await act(async () => result.current.verify(7));
    expect(data.size).toBe(1);

    act(() => result.current.clear());

    expect(result.current.items).toHaveLength(0);
    expect(result.current.verified.size).toBe(0);
    expect(result.current.failedIds.size).toBe(0);
    expect(result.current.busyIds.size).toBe(0);
    expect(result.current.pendingIds.size).toBe(0);
    expect(JSON.parse(data.get("assistant-thread-v2-u1") ?? "{}").items).toEqual([]);
  });

  it("keeps the thread across a remount through the same storage", async () => {
    askMock.mockResolvedValueOnce(makeCard({ headline: "Хадгалагдсан" }));
    const { storage } = memoryStorage();
    const first = setup(storage);

    await act(async () => first.result.current.ask("Асуулт"));
    first.unmount();

    const second = setup(storage);
    expect(second.result.current.items).toHaveLength(1);
    expect(second.result.current.items[0].card?.headline).toBe("Хадгалагдсан");
  });

  it("works without storage", async () => {
    askMock.mockResolvedValueOnce(makeCard());
    const { result } = setup(null);

    await act(async () => result.current.ask("Асуулт"));

    await waitFor(() => expect(result.current.items[0].card).not.toBeNull());
  });
});

describe("useAssistantThread: review fixes", () => {
  // A storage whose writes always fail, and whose reads find nothing: the thread can only live in memory.
  function failingWriteStorage() {
    const data = new Map<string, string>();
    const setItem = vi.fn(() => {
      throw new Error("quota full");
    });
    const storage = {
      getItem: (key: string) => data.get(key) ?? null,
      setItem,
      removeItem: (key: string) => {
        data.delete(key);
      },
    };
    return { storage: storage as unknown as Storage, data, setItem };
  }

  it("follow with an origin id marks only that item busy, even when two answers offer the same choice", async () => {
    const choices = [{ name: "Жил бүр", pick: PICK }];
    askMock.mockResolvedValueOnce(makeCard({ question_id: 9, choices }));
    askMock.mockResolvedValueOnce(makeCard({ question_id: 10, choices }));
    const pending = deferred<AssistantCard>();
    pickMock.mockReturnValueOnce(pending.promise);
    const { result } = setup();

    await act(async () => result.current.ask("Нэг"));
    await act(async () => result.current.ask("Хоёр"));
    const [first, second] = result.current.items.map((item) => item.id);
    act(() => result.current.follow("Жил бүр", PICK, second));

    expect(result.current.busyIds.has(second)).toBe(true);
    expect(result.current.busyIds.has(first)).toBe(false);

    await act(async () => pending.resolve(makeCard()));
    expect(result.current.busyIds.size).toBe(0);
  });

  it("two synchronous follows for the same origin send one request", async () => {
    askMock.mockResolvedValueOnce(makeCard({ question_id: 9, choices: [{ name: "Жил бүр", pick: PICK }] }));
    pickMock.mockResolvedValue(makeCard());
    const { result } = setup();

    await act(async () => result.current.ask("Асуулт"));
    const originId = result.current.items[0].id;
    act(() => {
      result.current.follow("Жил бүр", PICK, originId);
      result.current.follow("Жил бүр", PICK, originId);
    });

    expect(pickMock).toHaveBeenCalledTimes(1);
    expect(result.current.items).toHaveLength(2);
  });

  it("an answer that is not a valid card lands in failedIds with no card", async () => {
    const broken = makeCard();
    delete (broken as Partial<AssistantCard>).headline;
    askMock.mockResolvedValueOnce(broken);
    const { result } = setup();

    await act(async () => result.current.ask("Асуулт"));

    const id = result.current.items[0].id;
    expect(result.current.failedIds.has(id)).toBe(true);
    expect(result.current.items[0].card).toBeNull();
  });

  it("still shows the answer when setItem throws, kept in memory for this mount", async () => {
    askMock.mockResolvedValueOnce(makeCard({ headline: "Санах ойд" }));
    const { storage, setItem } = failingWriteStorage();
    const { result } = setup(storage);

    await act(async () => result.current.ask("Асуулт"));

    expect(setItem).toHaveBeenCalled();
    expect(result.current.items[0].card?.headline).toBe("Санах ойд");
  });

  it("a late answer after a userId change writes nothing to the old user's key", async () => {
    const answer = deferred<AssistantCard>();
    askMock.mockReturnValueOnce(answer.promise);
    const { storage, data, setItem } = memoryStorage();
    const { result, rerender } = setup(storage, "u1");

    act(() => result.current.ask("Асуулт"));
    expect(result.current.pendingIds.size).toBe(1);
    act(() => rerender({ id: "u2", store: storage }));
    expect(result.current.pendingIds.size).toBe(0);
    expect(result.current.items).toHaveLength(0);

    const writesBefore = setItem.mock.calls.length;
    await act(async () => answer.resolve(makeCard()));

    expect(setItem.mock.calls.length).toBe(writesBefore);
    const stored = JSON.parse(data.get("assistant-thread-v2-u1") ?? '{"items":[]}');
    expect(stored.items.every((item: { card: unknown }) => item.card === null)).toBe(true);
  });

  it("clear during an in-flight request does not bring the item back", async () => {
    const answer = deferred<AssistantCard>();
    askMock.mockReturnValueOnce(answer.promise);
    const { storage, data } = memoryStorage();
    const { result } = setup(storage);

    act(() => result.current.ask("Асуулт"));
    act(() => result.current.clear());
    await act(async () => answer.resolve(makeCard()));

    expect(result.current.items).toHaveLength(0);
    expect(result.current.failedIds.size).toBe(0);
    const stored = JSON.parse(data.get("assistant-thread-v2-u1") ?? '{"items":[]}');
    expect(stored.items).toEqual([]);
  });
});

describe("useAssistantThread: a follow-up without a pick is never retried as a question", () => {
  it("retry sends nothing and leaves the item unchanged", async () => {
    const { storage, data } = memoryStorage();
    data.set(
      "assistant-thread-v2-u1",
      JSON.stringify({ open: false, items: [{ id: "f1", q: "Сонголт", card: null, at: Date.now(), followed: true }] }),
    );
    const { result } = setup(storage);
    await act(async () => result.current.retry("f1"));
    expect(askMock).not.toHaveBeenCalled();
    expect(pickMock).not.toHaveBeenCalled();
    expect(result.current.items).toHaveLength(1);
    expect(result.current.items[0].retried).toBeUndefined();
  });
});
