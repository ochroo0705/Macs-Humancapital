import { describe, expect, it } from "vitest";
import type { AssistantCard } from "../../api/assistant";
import { createThreadStore, lastContext, MAX_CARD_JSON, placeholderCard } from "./threadStore";

const KEY = "assistant-thread-v2-1";
const PLACEHOLDER_HEADLINE = "Хариулт хадгалагдсангүй.";

// An in-memory stand-in for sessionStorage. `raw` lets a test write or inspect the stored string directly.
function memoryStorage() {
  const raw = new Map<string, string>();
  return {
    raw,
    getItem: (key: string) => (raw.has(key) ? (raw.get(key) as string) : null),
    setItem: (key: string, value: string) => {
      raw.set(key, String(value));
    },
    removeItem: (key: string) => {
      raw.delete(key);
    },
  };
}

// A fake clock the test moves by hand.
function fakeClock(start = 1000000) {
  let t = start;
  return {
    now: () => t,
    advance: (ms: number) => {
      t += ms;
    },
  };
}

function card(overrides: Partial<AssistantCard> = {}): AssistantCard {
  return { ...placeholderCard(null), kind: "table", headline: "Жагсаалт", ...overrides };
}

describe("createThreadStore storage guards", () => {
  it("reads empty and never throws on write when storage is null", () => {
    const store = createThreadStore(null, "1", fakeClock().now);
    expect(store.read()).toEqual({ open: false, items: [] });
    expect(() => store.setOpen(true)).not.toThrow();
    let id = "";
    expect(() => {
      id = store.addPending("q");
    }).not.toThrow();
    expect(typeof id).toBe("string");
    expect(() => store.resolve(id, card())).not.toThrow();
    expect(() => store.markRetried(id)).not.toThrow();
    expect(() => store.clear()).not.toThrow();
    expect(() => store.clearAll()).not.toThrow();
    expect(store.read()).toEqual({ open: false, items: [] });
  });

  it("reads empty and never throws when storage throws", () => {
    const broken = () => {
      throw new Error("storage blocked");
    };
    const store = createThreadStore({ getItem: broken, setItem: broken, removeItem: broken }, "1", fakeClock().now);
    expect(store.read()).toEqual({ open: false, items: [] });
    expect(() => store.setOpen(true)).not.toThrow();
    let id = "";
    expect(() => {
      id = store.addPending("q");
    }).not.toThrow();
    expect(typeof id).toBe("string");
    expect(() => store.resolve(id, card())).not.toThrow();
    expect(() => store.markRetried(id)).not.toThrow();
    expect(() => store.clear()).not.toThrow();
    expect(() => store.clearAll()).not.toThrow();
  });
});

describe("createThreadStore reading a stored thread", () => {
  it("reads corrupt JSON, an array, a number and null as empty", () => {
    for (const raw of ["{bad", "[1,2]", "42", "null"]) {
      const storage = memoryStorage();
      storage.raw.set(KEY, raw);
      const store = createThreadStore(storage, "1", fakeClock().now);
      expect(store.read()).toEqual({ open: false, items: [] });
    }
  });

  it("drops wrong-shaped items one by one and keeps the good ones", () => {
    const storage = memoryStorage();
    const at = 1000000;
    const good = { id: "a", q: "ok", card: null, at };
    const bad = [
      { id: "b", card: null, at },
      { id: 3, q: "x", card: null, at },
      { id: "e", q: "x", card: null, at: "1" },
      null,
      "text",
    ];
    storage.raw.set(KEY, JSON.stringify({ open: true, items: [good, ...bad] }));
    const store = createThreadStore(storage, "1", () => at);
    expect(store.read()).toEqual({ open: true, items: [{ ...good, card: null }] });

    storage.raw.set(KEY, JSON.stringify({ open: true, items: "nope" }));
    expect(store.read()).toEqual({ open: true, items: [] });
  });

  it("drops an item whose card is present but not a valid card", () => {
    const storage = memoryStorage();
    const at = 1000000;
    const valid = JSON.parse(JSON.stringify(card({ headline: "ok" })));
    storage.raw.set(
      KEY,
      JSON.stringify({
        open: false,
        items: [
          { id: "keep-missing", q: "x", at },
          { id: "keep-null", q: "x", card: null, at },
          { id: "drop-text", q: "x", card: "text", at },
          { id: "drop-kind", q: "x", card: { kind: 5 }, at },
          { id: "drop-array", q: "x", card: [1], at },
          { id: "drop-lines", q: "x", card: { ...valid, lines: "x" }, at },
          { id: "drop-links", q: "x", card: { ...valid, links: null }, at },
          { id: "drop-bool", q: "x", card: { ...valid, can_verify: "yes" }, at },
          { id: "drop-sql", q: "x", card: { ...valid, sql: { sql: 1 } }, at },
          { id: "keep-valid", q: "x", card: valid, at },
        ],
      })
    );
    const items = createThreadStore(storage, "1", () => at).read().items;
    expect(items.map((item) => item.id)).toEqual(["keep-missing", "keep-null", "keep-valid"]);
    expect(items[0].card).toBeNull();
    expect(items[1].card).toBeNull();
    expect(items[2].card?.headline).toBe("ok");
  });

  it("drops a stored item whose card has no lead string, as any invalid card", () => {
    const storage = memoryStorage();
    const at = 1000000;
    const valid = JSON.parse(JSON.stringify(card({ headline: "ok" })));
    const { lead: _lead, ...withoutLead } = valid;
    storage.raw.set(
      KEY,
      JSON.stringify({
        open: false,
        items: [
          { id: "drop-no-lead", q: "x", card: withoutLead, at },
          { id: "keep-lead", q: "x", card: { ...valid, lead: "Эхний алхам" }, at },
        ],
      })
    );
    const items = createThreadStore(storage, "1", () => at).read().items;
    expect(items.map((item) => item.id)).toEqual(["keep-lead"]);
    expect(items[0].card?.lead).toBe("Эхний алхам");
  });

  it("keeps a card whose JSON is exactly 50 000 characters as it is", () => {
    const storage = memoryStorage();
    const clock = fakeClock();
    const store = createThreadStore(storage, "1", clock.now);
    const base = JSON.stringify(card({ headline: "" })).length;
    const exact = card({ headline: "x".repeat(MAX_CARD_JSON - base) });
    expect(JSON.stringify(exact).length).toBe(MAX_CARD_JSON);
    const id = store.addPending("exact");
    store.resolve(id, exact);
    expect(store.read().items[0].card).toEqual(exact);
  });

  it("replaces a card of 50 001 characters with the placeholder, keeping its context", () => {
    const storage = memoryStorage();
    const clock = fakeClock();
    const store = createThreadStore(storage, "1", clock.now);
    const base = JSON.stringify(card({ headline: "", context: "department=3" })).length;
    const over = card({ headline: "x".repeat(MAX_CARD_JSON - base + 1), context: "department=3" });
    expect(JSON.stringify(over).length).toBe(MAX_CARD_JSON + 1);
    const id = store.addPending("over");
    store.resolve(id, over);
    expect(store.read().items[0].card).toEqual(placeholderCard("department=3"));
  });

  it("drops a context over 2000 characters on resolve and on read, keeping the card", () => {
    const storage = memoryStorage();
    const clock = fakeClock();
    const store = createThreadStore(storage, "1", clock.now);
    const id = store.addPending("long context");
    store.resolve(id, card({ headline: "answer", context: "x".repeat(2001) }));
    const resolved = store.read().items[0].card;
    expect(resolved?.headline).toBe("answer");
    expect(resolved?.context).toBeNull();

    const at = clock.now();
    storage.raw.set(
      KEY,
      JSON.stringify({ open: false, items: [{ id: "r", q: "x", card: card({ headline: "kept", context: "x".repeat(2001) }), at }] })
    );
    const onRead = createThreadStore(storage, "1", clock.now).read().items[0].card;
    expect(onRead?.headline).toBe("kept");
    expect(onRead?.context).toBeNull();
  });

  it("makes resolve a no-op for a card that is not an object or has no kind", () => {
    const storage = memoryStorage();
    const clock = fakeClock();
    const store = createThreadStore(storage, "1", clock.now);
    const id = store.addPending("q");
    const before = storage.raw.get(KEY);
    store.resolve(id, "text" as unknown as AssistantCard);
    store.resolve(id, { headline: "no kind" } as unknown as AssistantCard);
    expect(storage.raw.get(KEY)).toBe(before);
    expect(store.read().items[0].card).toBeNull();
  });

  it("drops items older than one hour, using the injected clock", () => {
    const storage = memoryStorage();
    const clock = fakeClock();
    const store = createThreadStore(storage, "1", clock.now);
    store.addPending("old");
    clock.advance(3600001);
    expect(store.read().items).toEqual([]);

    store.addPending("fresh");
    clock.advance(3600000 - 1000);
    const items = store.read().items;
    expect(items).toHaveLength(1);
    expect(items[0].q).toBe("fresh");
  });

  it("keeps only the newest ten when eleven are added", () => {
    const storage = memoryStorage();
    const clock = fakeClock();
    const store = createThreadStore(storage, "1", clock.now);
    for (let i = 0; i < 11; i += 1) {
      store.addPending("q" + i);
      clock.advance(1);
    }
    const questions = store.read().items.map((item) => item.q);
    expect(questions).toHaveLength(10);
    expect(questions[0]).toBe("q1");
    expect(questions[9]).toBe("q10");
  });

  it("keeps users apart", () => {
    const storage = memoryStorage();
    const clock = fakeClock();
    const first = createThreadStore(storage, "1", clock.now);
    const second = createThreadStore(storage, "2", clock.now);
    first.addPending("only for user 1");
    expect(first.read().items).toHaveLength(1);
    expect(second.read().items).toEqual([]);
    expect(storage.raw.has("assistant-thread-v2-1")).toBe(true);
  });
});

describe("createThreadStore ids and answers", () => {
  it("returns unique ids even within one millisecond", () => {
    const storage = memoryStorage();
    const clock = fakeClock();
    const first = createThreadStore(storage, "1", clock.now);
    const second = createThreadStore(storage, "1", clock.now);
    const a = first.addPending("a");
    const b = second.addPending("b");
    const c = first.addPending("c");
    expect(new Set([a, b, c]).size).toBe(3);
  });

  it("keeps a pending question with a null card until it is resolved", () => {
    const storage = memoryStorage();
    const clock = fakeClock();
    const store = createThreadStore(storage, "1", clock.now);
    const id = store.addPending("question");
    expect(createThreadStore(storage, "1", clock.now).read().items[0].card).toBeNull();

    const answer = card({ context: "department=3" });
    store.resolve(id, answer);
    const again = createThreadStore(storage, "1", clock.now).read().items[0];
    expect(again.id).toBe(id);
    expect(again.q).toBe("question");
    expect(again.card).toEqual(answer);
  });

  it("replaces a card over 50 000 characters with a placeholder that keeps its context", () => {
    const storage = memoryStorage();
    const clock = fakeClock();
    const store = createThreadStore(storage, "1", clock.now);
    const id = store.addPending("big");
    store.resolve(id, card({ headline: "а".repeat(50001), context: "department=3&q=1" }));

    const item = store.read().items[0];
    expect(item.card).toEqual({ ...placeholderCard("department=3&q=1") });
    expect(item.card?.kind).toBe("message");
    expect(item.card?.headline).toBe(PLACEHOLDER_HEADLINE);
    expect(item.card?.context).toBe("department=3&q=1");
    expect(lastContext(store.read().items)).toBe("department=3&q=1");
  });

  it("replaces a stored card over 50 000 characters on read, with null context when it has none", () => {
    const storage = memoryStorage();
    const at = 1000000;
    const huge = card({ headline: "а".repeat(60000), context: null });
    storage.raw.set(KEY, JSON.stringify({ open: false, items: [{ id: "a", q: "x", card: huge, at }] }));
    const item = createThreadStore(storage, "1", () => at).read().items[0];
    expect(item.card).toEqual(placeholderCard(null));
    expect(item.card?.context).toBeNull();
  });

  it("builds the placeholder card with every field set to its empty value", () => {
    expect(placeholderCard("ctx")).toEqual({
      ask_more: "",
      ask_note: "",
      can_verify: false,
      chips: [],
      choices: [],
      context: "ctx",
      headline: PLACEHOLDER_HEADLINE,
      hint: "",
      kind: "message",
      lead: "",
      lines: [],
      links: [],
      more_note: "",
      not_applied: [],
      note: "",
      open_parts: [],
      people: [],
      people_heading: "",
      people_more: false,
      question_id: 0,
      sql: null,
      workspace_ok: false,
    });
  });
});

describe("createThreadStore pick bodies", () => {
  const pick = { chart_by: "", chart_kind: "", id: 1, param: "", query: "a=1", rest: [], want: "" };

  it("keeps a valid pick on the item", () => {
    const storage = memoryStorage();
    const store = createThreadStore(storage, "1", fakeClock().now);
    store.addPending("q", pick);
    expect(createThreadStore(storage, "1", fakeClock().now).read().items[0].pick).toEqual(pick);
  });

  it("drops a pick that is not a plain object or whose query is longer than 2000, keeping the item", () => {
    const storage = memoryStorage();
    const at = 1000000;
    storage.raw.set(
      KEY,
      JSON.stringify({
        open: false,
        items: [
          { id: "a", q: "x", card: null, at, pick: "text" },
          { id: "b", q: "x", card: null, at, pick: [1] },
          { id: "c", q: "x", card: null, at, pick: { ...pick, query: "a".repeat(2001) } },
          { id: "d", q: "x", card: null, at, pick: { ...pick, rest: [["a"]] } },
          { id: "e", q: "x", card: null, at, pick: { ...pick, id: "7" } },
          { id: "f", q: "x", card: null, at, pick },
        ],
      })
    );
    const items = createThreadStore(storage, "1", () => at).read().items;
    expect(items.map((item) => item.id)).toEqual(["a", "b", "c", "d", "e", "f"]);
    for (const dropped of items.slice(0, 5)) expect("pick" in dropped).toBe(false);
    expect(items[5].pick).toEqual(pick);
  });

  it("marks an item retried", () => {
    const storage = memoryStorage();
    const clock = fakeClock();
    const store = createThreadStore(storage, "1", clock.now);
    const id = store.addPending("q");
    store.markRetried(id);
    expect(store.read().items[0].retried).toBe(true);
  });
});

describe("createThreadStore clearing", () => {
  it("clear keeps the open flag and empties the items", () => {
    const storage = memoryStorage();
    const store = createThreadStore(storage, "1", fakeClock().now);
    store.setOpen(true);
    store.addPending("q");
    store.clear();
    expect(store.read()).toEqual({ open: true, items: [] });
  });

  it("clearAll removes the key", () => {
    const storage = memoryStorage();
    const store = createThreadStore(storage, "1", fakeClock().now);
    store.setOpen(true);
    store.addPending("again");
    store.clearAll();
    expect(storage.raw.has(KEY)).toBe(false);
    expect(store.read()).toEqual({ open: false, items: [] });
  });
});

describe("lastContext", () => {
  const answered = (context: string | null, q = "q") => ({
    id: q,
    q,
    card: card({ context }),
    at: 1,
  });
  const pending = (q = "p") => ({ id: q, q, card: null, at: 1 });

  it("is null for an empty thread or when nothing is answered", () => {
    expect(lastContext([])).toBeNull();
    expect(lastContext([pending()])).toBeNull();
  });

  it("returns the context of the only answer", () => {
    expect(lastContext([answered("a=1")])).toBe("a=1");
  });

  it("uses the newest answer only: a newer answer without context gives null", () => {
    expect(lastContext([answered("a=1"), answered(null)])).toBeNull();
    expect(lastContext([answered("a=1"), answered("")])).toBeNull();
  });

  it("is not hidden by an unanswered question after the answer", () => {
    expect(lastContext([answered("a=1"), pending()])).toBe("a=1");
    expect(lastContext([answered("a=1"), answered("b=2"), pending()])).toBe("b=2");
  });

  it("skips a retried item as not answered", () => {
    const retried = { ...answered("b=2"), retried: true };
    expect(lastContext([answered("a=1"), retried])).toBe("a=1");
  });
});

describe("createThreadStore memory mirror", () => {
  it("keeps the thread in memory when storage is null, for this store instance only", () => {
    const store = createThreadStore(null, "1", fakeClock().now);
    const id = store.addPending("q");
    store.resolve(id, card({ context: "a=1" }));
    expect(store.read().items).toHaveLength(1);
    expect(store.read().items[0].card?.headline).toBe("Жагсаалт");
    expect(lastContext(store.read().items)).toBe("a=1");

    const other = createThreadStore(null, "1", fakeClock().now);
    expect(other.read().items).toHaveLength(0);
  });

  it("keeps the thread in memory when setItem throws, while getItem still works", () => {
    const raw = memoryStorage();
    const storage = {
      ...raw,
      setItem: () => {
        throw new Error("quota full");
      },
    };
    const store = createThreadStore(storage, "1", fakeClock().now);
    const id = store.addPending("q");
    expect(() => store.resolve(id, card())).not.toThrow();
    expect(store.read().items).toHaveLength(1);
    expect(store.read().items[0].card?.headline).toBe("Жагсаалт");
    expect(raw.raw.has(KEY)).toBe(false);
  });

  it("drops the memory copy once a write reaches storage again", () => {
    const raw = memoryStorage();
    let failing = true;
    const storage = {
      ...raw,
      setItem: (key: string, value: string) => {
        if (failing) throw new Error("quota full");
        raw.setItem(key, value);
      },
    };
    const store = createThreadStore(storage, "1", fakeClock().now);
    store.addPending("first");
    failing = false;
    store.addPending("second");
    expect(JSON.parse(raw.raw.get(KEY) as string).items).toHaveLength(2);
    expect(store.read().items).toHaveLength(2);
  });

  it("a follow-up whose stored pick is invalid stays marked as followed, a typed question is not", () => {
    const storage = memoryStorage();
    const at = 1000000;
    storage.raw.set(
      KEY,
      JSON.stringify({
        open: false,
        items: [
          { id: "f", q: "сонголт", card: null, at, pick: "broken" },
          { id: "t", q: "асуулт", card: null, at },
        ],
      }),
    );
    const items = createThreadStore(storage, "1", () => at).read().items;
    expect(items[0].followed).toBe(true);
    expect(items[0].pick).toBeUndefined();
    expect(items[1].followed).toBeUndefined();
  });
});

describe("createThreadStore followed flag and clear", () => {
  it("keeps followed on a stored follow-up whose pick is dropped for an over-long query", () => {
    const storage = memoryStorage();
    const at = 1000000;
    const pick = { chart_by: "", chart_kind: "", id: 3, param: "employee", query: "a".repeat(2001), rest: [], want: "list" };
    storage.raw.set(
      KEY,
      JSON.stringify({ open: false, items: [{ id: "f", q: "сонголт", card: null, at, followed: true, pick }] }),
    );
    const items = createThreadStore(storage, "1", () => at).read().items;
    expect(items[0].pick).toBeUndefined();
    expect(items[0].followed).toBe(true);
  });

  it("clear on an empty thread writes nothing to storage", () => {
    const storage = memoryStorage();
    let writes = 0;
    const setItem = storage.setItem;
    storage.setItem = (key: string, value: string) => {
      writes += 1;
      setItem(key, value);
    };
    createThreadStore(storage, "1", fakeClock().now).clear();
    expect(writes).toBe(0);
    expect(storage.raw.has(KEY)).toBe(false);
  });
});
