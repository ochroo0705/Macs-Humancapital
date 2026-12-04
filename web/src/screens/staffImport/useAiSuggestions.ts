import { useAiGuesses } from "../../api/staffImport";

// The AI's guesses for a first visit of the map page (docs/UI_RULES.md §8c): asked once, after the page is shown.
// idle: nothing to ask (a mapping was saved). waiting: the answer has not come, or the guesses on the cache are stale
// (a reread marks them so; the next mount asks again). done: the suggestions, to be applied by the page. failed: the
// provider failed; the page keeps the hand-made map. The page applies the guesses (it knows which selects are still
// empty), so this hook only reports them.
export type AiStatus = "idle" | "waiting" | "done" | "failed";

export function useAiSuggestions(
  id: string,
  pending: boolean,
): { status: AiStatus; guesses: Record<string, string> | null } {
  const query = useAiGuesses(id, pending);
  if (!pending) return { status: "idle", guesses: null };
  if (query.data === undefined || query.isStale) return { status: "waiting", guesses: null };
  if (query.data.failed) return { status: "failed", guesses: null };
  return { status: "done", guesses: query.data.suggestions };
}
