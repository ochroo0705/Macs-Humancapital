// The assistant panel's thread (spec 2026-11-05-assistant-panel), ported from app/static/js/thread_store.js. The
// conversation lives in sessionStorage, one key per user, so a page change keeps it and closing the tab drops it. Every
// storage call is guarded: a blocked or full storage just means the thread is not kept, and nothing here throws.
import type { AssistantCard, AssistantPickBody } from "../../api/assistant";

export type ThreadItem = {
  id: string;
  q: string;
  card: AssistantCard | null;
  at: number;
  pick?: AssistantPickBody;
  // True for a follow-up's question, even when its pick was dropped as invalid: such an item is never retried as a typed
  // question (palette.js restoreUnanswered).
  followed?: boolean;
  retried?: boolean;
};

export type Thread = { open: boolean; items: ThreadItem[] };

export type ThreadStorage = Pick<Storage, "getItem" | "setItem" | "removeItem">;

export type ThreadStore = {
  read(): Thread;
  setOpen(open: boolean): void;
  addPending(q: string, pick?: AssistantPickBody): string;
  resolve(id: string, card: AssistantCard): void;
  markRetried(id: string): void;
  clear(): void;
  clearAll(): void;
};

export const MAX_ITEMS = 10;
export const MAX_AGE_MS = 3_600_000; // an item older than an hour is dropped when the thread is read
export const MAX_CARD_JSON = 50_000; // a longer answer is stored as a placeholder (the live page still shows it in full)
const MAX_FIELD = 2000; // a pick's query, or an answer's context, is kept only up to this length
const PLACEHOLDER_HEADLINE = "Хариулт хадгалагдсангүй."; // needs native read

// Shared by every store on the page, so two stores never hand out the same id in the same millisecond.
let counter = 0;

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const isStr = (v: unknown): v is string => typeof v === "string";
const isBool = (v: unknown): v is boolean => typeof v === "boolean";
const isNum = (v: unknown): v is number => typeof v === "number";
const isList = (v: unknown, each: (x: unknown) => boolean): boolean => Array.isArray(v) && v.every(each);
const isStrPair = (v: unknown): boolean => Array.isArray(v) && v.length === 2 && isStr(v[0]) && isStr(v[1]);
const isColumn = (v: unknown): boolean => Array.isArray(v) && v.length === 2 && isStr(v[0]) && isBool(v[1]);

// Shape guards driven by the AssistantCardOut and AssistantPickBodyOut schemas in web/src/api/schema.d.ts.
function isLink(v: unknown): boolean {
  return isPlainObject(v) && isStr(v.label) && isStr(v.path) && (v.open === null || isPlainObject(v.open));
}

function isPerson(v: unknown): boolean {
  return isPlainObject(v) && isStr(v.initials) && isStr(v.job) && isBool(v.left) && isStr(v.name) &&
    (v.link === null || isLink(v.link));
}

function isPick(v: unknown): v is AssistantPickBody {
  return isPlainObject(v) && isStr(v.chart_by) && isStr(v.chart_kind) && isNum(v.id) && isStr(v.param) &&
    isStr(v.query) && isList(v.rest, isStrPair) && isStr(v.want);
}

function isChoice(v: unknown): boolean {
  return isPlainObject(v) && isStr(v.name) && isPick(v.pick);
}

function isSql(v: unknown): boolean {
  return isPlainObject(v) && isStr(v.caution) && isList(v.columns, isColumn) &&
    isList(v.rows, (row) => isList(row, isColumn)) && isBool(v.salary) && isNum(v.shown) && isStr(v.sql) &&
    isNum(v.total);
}

export function isCard(v: unknown): v is AssistantCard {
  return isPlainObject(v) &&
    isStr(v.ask_more) && isStr(v.ask_note) && isBool(v.can_verify) &&
    isList(v.chips, isStr) && isList(v.choices, isChoice) &&
    (v.context === null || isStr(v.context)) &&
    isStr(v.headline) && isStr(v.hint) && isStr(v.kind) && isStr(v.lead) &&
    isList(v.lines, isStr) && isList(v.links, isLink) && isStr(v.more_note) &&
    isList(v.not_applied, isStr) && isStr(v.note) && isList(v.open_parts, isStr) &&
    isList(v.people, isPerson) && isStr(v.people_heading) && isBool(v.people_more) &&
    isNum(v.question_id) && (v.sql === null || isSql(v.sql)) && isBool(v.workspace_ok);
}

// A context is kept only when it is a non-empty string of at most MAX_FIELD characters.
function validContext(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= MAX_FIELD;
}

// The card stored in place of an answer too long to keep. It keeps the answer's context, so the next typed question
// still sends the same `prev`.
export function placeholderCard(context: string | null): AssistantCard {
  return {
    ask_more: "",
    ask_note: "",
    can_verify: false,
    chips: [],
    choices: [],
    context,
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
  };
}

// A valid card, stored as it is. An over-long context is dropped, and a card whose JSON is over MAX_CARD_JSON is replaced
// by the placeholder (keeping the context).
function normalizeCard(card: AssistantCard): AssistantCard {
  const context = validContext(card.context) ? card.context : null;
  const next: AssistantCard = { ...card, context };
  if (JSON.stringify(next).length > MAX_CARD_JSON) return placeholderCard(context);
  return next;
}

// A stored pick is kept only when it has the schema's shape and a query of at most MAX_FIELD characters; otherwise the
// item keeps its card but loses the pick.
function cleanPick(value: unknown): AssistantPickBody | undefined {
  if (!isPick(value) || value.query.length > MAX_FIELD) return undefined;
  return value;
}

// The stored items are checked one by one: a wrong-shaped item is dropped, and the rest of the thread still reads.
function isItem(value: unknown): value is Record<string, unknown> {
  return isPlainObject(value) && isStr(value.id) && isStr(value.q) && isNum(value.at);
}

// A stored item as a ThreadItem. A missing or null card is an unanswered question; a card that is present but not a valid
// card drops the whole item (null is returned).
function toItem(raw: Record<string, unknown>): ThreadItem | null {
  let card: AssistantCard | null = null;
  if (raw.card !== undefined && raw.card !== null) {
    if (!isCard(raw.card)) return null;
    card = normalizeCard(raw.card);
  }
  const item: ThreadItem = { id: raw.id as string, q: raw.q as string, card, at: raw.at as number };
  const pick = cleanPick(raw.pick);
  if (pick) item.pick = pick;
  if (raw.followed === true || (raw.pick !== undefined && raw.pick !== null)) item.followed = true;
  if (raw.retried === true) item.retried = true;
  return item;
}

export function createThreadStore(storage: ThreadStorage | null, userId: string, now: () => number): ThreadStore {
  const key = "assistant-thread-v2-" + userId;

  // The thread kept in memory by this store instance while storage is null or a write fails. It is never persisted and it
  // dies with the store (a new user gets a new store). Once a write reaches storage again, it is dropped.
  let mirror: string | null = null;

  // The stored thread, cleaned up. Missing, corrupt or wrong-shaped data reads as empty, and a storage that throws reads
  // as empty too, unless the thread is in memory.
  function load(): Thread {
    let data: unknown = null;
    try {
      let raw: string | null = null;
      if (mirror !== null) raw = mirror;
      else raw = storage ? storage.getItem(key) : null;
      data = raw == null ? null : JSON.parse(raw);
    } catch {
      data = null;
    }
    if (!isPlainObject(data)) return { open: false, items: [] };
    const cutoff = now() - MAX_AGE_MS;
    const stored: unknown[] = Array.isArray(data.items) ? data.items : [];
    const items: ThreadItem[] = [];
    for (const raw of stored) {
      if (!isItem(raw) || (raw.at as number) < cutoff) continue;
      const item = toItem(raw);
      if (item) items.push(item);
    }
    return { open: data.open === true, items: items.slice(-MAX_ITEMS) };
  }

  function save(data: Thread): void {
    const json = JSON.stringify(data);
    try {
      if (!storage) throw new Error("no storage");
      storage.setItem(key, json);
      mirror = null;
    } catch {
      // storage blocked, missing or full: the thread is kept in memory for this store instance
      mirror = json;
    }
  }

  return {
    read: load,

    setOpen(open: boolean): void {
      const data = load();
      data.open = open;
      save(data);
    },

    // A question waiting for its answer (card null). `pick` is the body of a follow-up button's question, so the item can
    // ask the same follow-up again after a page change; none for a typed question. Returns the item's id.
    addPending(q: string, pick?: AssistantPickBody): string {
      counter += 1;
      const at = now();
      const item: ThreadItem = { id: at + "-" + counter, q: String(q), card: null, at };
      const cleanedPick = cleanPick(pick);
      if (cleanedPick) item.pick = cleanedPick;
      if (pick !== undefined) item.followed = true;
      const data = load();
      data.items = data.items.concat([item]).slice(-MAX_ITEMS);
      save(data);
      return item.id;
    },

    // The answer's card. A card that is not a valid card is ignored (nothing is saved). A card too long to keep is stored
    // as the placeholder, with its context.
    resolve(id: string, card: AssistantCard): void {
      if (!isCard(card)) return;
      const stored = normalizeCard(card);
      const data = load();
      for (const item of data.items) {
        if (item.id === id) item.card = stored;
      }
      save(data);
    },

    // The item stays in the thread without a usable answer: it is skipped by lastContext and gets a retry button.
    markRetried(id: string): void {
      const data = load();
      for (const item of data.items) {
        if (item.id === id) item.retried = true;
      }
      save(data);
    },

    // Empties the thread but keeps whether the panel was open.
    clear(): void {
      const current = load();
      if (current.items.length === 0) return;
      save({ open: current.open, items: [] });
    },

    clearAll(): void {
      mirror = null;
      try {
        if (storage) storage.removeItem(key);
      } catch {
        // storage blocked: nothing to remove
      }
    },
  };
}

// The context of the thread's newest answered item, for the next typed question's `prev`. An item counts as answered when
// it has a card and is not retried. Only that newest item counts: when it has no context, the result is null, even if an
// older answer had one. An unanswered question after it does not hide it.
export function lastContext(items: ThreadItem[]): string | null {
  for (let i = items.length - 1; i >= 0; i -= 1) {
    const item = items[i];
    if (item.card && !item.retried) return validContext(item.card.context) ? item.card.context : null;
  }
  return null;
}
