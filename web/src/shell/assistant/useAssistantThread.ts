// The assistant panel's conversation as a React hook. The thread lives in the store (threadStore.ts); this hook keeps a
// snapshot of it in state and sends the requests. Each store has its own AbortController: it is aborted when the store
// changes (a new user or storage) and on unmount, and a request that finishes after that writes nothing.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { askAssistant, pickAssistant, verifyAssistant, type AssistantCard, type AssistantPickBody } from "../../api/assistant";
import { metaQueryOptions } from "../../api/meta";
import { browserStorage } from "../palette/PalettePanelContext";
import { createThreadStore, isCard, lastContext, type ThreadItem, type ThreadStore } from "./threadStore";

type Thread = { items: ThreadItem[] };

export type AssistantThread = {
  items: ThreadItem[];
  pendingIds: Set<string>;
  failedIds: Set<string>;
  busyIds: Set<string>;
  verified: Set<number>;
  ask(q: string): void;
  follow(label: string, pick: AssistantPickBody, originId?: string): void;
  retry(id: string): void;
  verify(questionId: number): Promise<void>;
  clear(): void;
};

function withAdded<T>(set: Set<T>, value: T): Set<T> {
  const next = new Set(set);
  next.add(value);
  return next;
}

function withRemoved<T>(set: Set<T>, value: T): Set<T> {
  const next = new Set(set);
  next.delete(value);
  return next;
}

// Fallback when a follow gives no origin id: the item whose card offers this pick as a choice.
function originOf(items: ThreadItem[], pick: AssistantPickBody): string | null {
  const key = JSON.stringify(pick);
  for (const item of items) {
    if (item.card?.choices.some((choice) => JSON.stringify(choice.pick) === key)) return item.id;
  }
  return null;
}

export function useAssistantThread(userId: string, storage: Storage | null = browserStorage("sessionStorage")): AssistantThread {
  const queryClient = useQueryClient();
  const store: ThreadStore = useMemo(
    () => createThreadStore(storage, userId, () => Date.now()),
    [storage, userId],
  );

  // The snapshot is tied to the store it was read from, so a new user or storage reads the thread again.
  const [snap, setSnap] = useState<{ store: ThreadStore; thread: Thread }>(() => ({ store, thread: store.read() }));
  const thread: Thread = snap.store === store ? snap.thread : store.read();

  const [pendingIds, setPendingIds] = useState<Set<string>>(() => new Set());
  const [failedIds, setFailedIds] = useState<Set<string>>(() => new Set());
  const [busyIds, setBusyIds] = useState<Set<string>>(() => new Set());
  const [verified, setVerified] = useState<Set<number>>(() => new Set());

  // The live controller: aborted when the store changes or the hook unmounts. A request checks its own controller
  // before it writes anything.
  const controller = useRef<AbortController | null>(null);
  // Question ids whose verify request is in flight, and origin keys whose follow is in flight. Refs, so a second call in
  // the same tick sees the first.
  const verifying = useRef<Set<number>>(new Set());
  const following = useRef<Set<string>>(new Set());

  useEffect(() => {
    const ctrl = new AbortController();
    controller.current = ctrl;
    // A new store means a new user or storage: the snapshot and every per-thread set start again.
    setSnap({ store, thread: store.read() });
    setPendingIds(new Set());
    setFailedIds(new Set());
    setBusyIds(new Set());
    setVerified(new Set());
    return () => ctrl.abort();
  }, [store]);

  const refresh = useCallback(() => {
    setSnap({ store, thread: store.read() });
  }, [store]);

  // Sends one request for item `id` and fills the item with its card, or marks it failed. A card that is not a valid card
  // is a failure too.
  const settle = useCallback(
    async (id: string, send: (signal: AbortSignal | undefined) => Promise<AssistantCard>) => {
      const ctrl = controller.current;
      const live = () => ctrl !== null && !ctrl.signal.aborted;
      setPendingIds((prev) => withAdded(prev, id));
      try {
        const card = await send(ctrl?.signal);
        if (!live()) return;
        if (!isCard(card)) throw new Error("invalid assistant card");
        store.resolve(id, card);
        setFailedIds((prev) => withRemoved(prev, id));
        refresh();
      } catch (error) {
        if (!live()) return;
        if ((error as { code?: string }).code === "assistant_off") {
          void queryClient.invalidateQueries({ queryKey: metaQueryOptions.queryKey });
        }
        // An item that was cleared while its request was in flight is not marked failed.
        if (store.read().items.some((item) => item.id === id)) setFailedIds((prev) => withAdded(prev, id));
      } finally {
        if (live()) setPendingIds((prev) => withRemoved(prev, id));
      }
    },
    [queryClient, refresh, store],
  );

  const ask = useCallback(
    (q: string) => {
      const prev = lastContext(store.read().items);
      const id = store.addPending(q);
      refresh();
      void settle(id, (signal) => askAssistant(queryClient, q, prev, signal));
    },
    [queryClient, refresh, settle, store],
  );

  const follow = useCallback(
    (label: string, pick: AssistantPickBody, originId?: string) => {
      // One request per origin: a second press while the first is in flight sends nothing.
      const key = originId ?? "pick:" + JSON.stringify(pick);
      if (following.current.has(key)) return;
      following.current.add(key);
      const ctrl = controller.current;
      const origin = originId ?? originOf(store.read().items, pick);
      const id = store.addPending(label, pick);
      refresh();
      if (origin !== null) setBusyIds((prev) => withAdded(prev, origin));
      void settle(id, (signal) => pickAssistant(queryClient, pick, signal)).finally(() => {
        following.current.delete(key);
        if (origin !== null && ctrl !== null && !ctrl.signal.aborted) setBusyIds((prev) => withRemoved(prev, origin));
      });
    },
    [queryClient, refresh, settle, store],
  );

  const retry = useCallback(
    (id: string) => {
      const old = store.read().items.find((item) => item.id === id);
      if (!old) return;
      // A follow-up without a usable pick is never retried as a typed question.
      if (old.followed && !old.pick) return;
      store.markRetried(id);
      setFailedIds((prev) => withRemoved(prev, id));
      const newId = store.addPending(old.q, old.pick);
      refresh();
      if (old.pick) {
        const pick = old.pick;
        void settle(newId, (signal) => pickAssistant(queryClient, pick, signal));
      } else {
        const prev = lastContext(store.read().items);
        void settle(newId, (signal) => askAssistant(queryClient, old.q, prev, signal));
      }
    },
    [queryClient, refresh, settle, store],
  );

  const verify = useCallback(
    async (questionId: number) => {
      if (verifying.current.has(questionId)) return;
      verifying.current.add(questionId);
      const ctrl = controller.current;
      // The answer that carries this question id. Follow answers have question_id 0, so verify is never offered for them.
      const owner = store.read().items.find((item) => item.card?.question_id === questionId);
      if (owner) setBusyIds((prev) => withAdded(prev, owner.id));
      try {
        const ok = await verifyAssistant(queryClient, questionId);
        if (ctrl !== null && !ctrl.signal.aborted && ok) setVerified((prev) => withAdded(prev, questionId));
      } catch {
        // a failed verify leaves the question unverified; the button comes back
      } finally {
        verifying.current.delete(questionId);
        if (owner && ctrl !== null && !ctrl.signal.aborted) setBusyIds((prev) => withRemoved(prev, owner.id));
      }
    },
    [queryClient, store],
  );

  const clear = useCallback(() => {
    store.clear();
    setSnap({ store, thread: store.read() });
    setPendingIds(new Set());
    setFailedIds(new Set());
    setBusyIds(new Set());
    setVerified(new Set());
  }, [store]);

  return {
    items: thread.items,
    pendingIds,
    failedIds,
    busyIds,
    verified,
    ask,
    follow,
    retry,
    verify,
    clear,
  };
}
