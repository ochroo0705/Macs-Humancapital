import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { verifyAssistant } from "../../api/assistant";
import {
  useAskTab,
  useUndoTab,
  WorkspaceOffError,
  WorkspaceWriteError,
  type WorkspaceChatOut,
} from "../../api/assistantWorkspace";
import { errorText } from "./TabMenu";

// Port of the question box and the strip under the log in app/assistant/templates/assistant/_ws_chat.html: the zero-rows
// caution, the verify button, the undo button, the error line and the form («Илгээх»). While a line is on its way the
// sent line and the working line go to the log (ChatHistory, through onSending), the box and the button are disabled,
// and after 120 seconds with no answer the line comes back and the page is usable again. Every text is React text.

export const CHAT_INPUT_LABEL = "Асуулт бичих";
export const CHAT_INPUT_PLACEHOLDER = "Жишээ нь: хэлтсээр бүлэглэ, нас нэм…";
export const CHAT_MAX_LENGTH = 500;
export const SEND_TEXT = "Илгээх";
export const UNDO_TEXT = "↶ Буцаах";
export const VERIFY_TEXT = "Зөв гэж тэмдэглэх"; // needs native read
export const VERIFIED_TEXT = "Шалгагчид илгээлээ"; // needs native read
export const VERIFY_HELP = "Хариулт зөв бол тэмдэглэвэл шалгагч үзээд ирээдүйд ижил асуултад ашиглана."; // needs native read
export const ZERO_ROWS_TEXT = "Энэ өөрчлөлтийн дараа нэг ч мөр үлдсэнгүй. Асуулт буруу ойлгогдсон байж магадгүй.";
export const ZERO_ROWS_UNDO_TEXT = " Өмнөх хүснэгтээ «Буцаах» товчоор сэргээнэ.";
export const NETWORK_TEXT = "Холбогдож чадсангүй. Дахин оролдоно уу.";
// How long a line may wait for its answer before the page gives up on it (the request itself is not cancelled).
export const WAIT_LIMIT_MS = 120_000;

export function undoTitle(versionCount: number): string {
  return `Хувилбар ${versionCount}. Өмнөх хувилбар руу буцна`;
}

// The line for a failed write. A refusal from the server shows its own line (a closed tab shows its not-found line); a
// request that never got an answer (a thrown network error) shows the network line, not the generic one.
export function failureText(err: unknown): string {
  if (err instanceof WorkspaceWriteError || err instanceof WorkspaceOffError) return errorText(err);
  return NETWORK_TEXT;
}

// The question box and what sits above it. `tab` is the tab the questions go to; `onSending` tells the log which line is
// on its way (its text, trimmed) and `null` when it is not, so the log shows the sent line and the working line.
// `expanded` and `onToggleExpanded` are the dock's state and its «Яриа» history toggle, in the strip under the log.
export function ChatBox({
  tab,
  chat,
  onSending,
  expanded,
  onToggleExpanded,
}: {
  tab: { id: number };
  chat: WorkspaceChatOut;
  onSending: (text: string | null) => void;
  expanded: boolean;
  onToggleExpanded: () => void;
}) {
  const queryClient = useQueryClient();
  const ask = useAskTab(tab.id);
  const undo = useUndoTab(tab.id);
  const [draft, setDraft] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [zeroRows, setZeroRows] = useState(false);
  const [verifiedHere, setVerifiedHere] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  // Each line gets a number; a line that was given up on (120 s) no longer owns the box, so its late answer does nothing here.
  const lineNo = useRef(0);
  // True from the send until the line is settled or given up: a second submit meanwhile sends nothing.
  const inFlight = useRef(false);
  const verifyBusy = useRef(false);
  const focusWanted = useRef(false);

  // The box is disabled while a line is on its way, so the caret goes back to it once the line is settled.
  useEffect(() => {
    if (!waiting && focusWanted.current) {
      focusWanted.current = false;
      inputRef.current?.focus();
    }
  }, [waiting]);

  // Sends one line to the tab. `fromBox` is true when the line is the typed draft: then the box is cleared while the
  // line is on its way and the text comes back into it when the line fails or is given up. A chip (fromBox false)
  // leaves the typed draft alone and puts nothing back into the box, so a failed chip shows its line only.
  async function send(text: string, fromBox: boolean) {
    if (text.trim() === "" || waiting || inFlight.current) return;
    inFlight.current = true;
    const id = ++lineNo.current;
    setError(null);
    if (fromBox) setDraft("");
    setWaiting(true);
    onSending(text.trim());
    const timer = setTimeout(() => {
      if (lineNo.current !== id) return;
      // Given up: the line comes back into the box and the box is usable. The request is not cancelled; a late answer
      // is handled below.
      lineNo.current++;
      inFlight.current = false;
      setError(NETWORK_TEXT);
      if (fromBox) setDraft(text);
      onSending(null);
      setWaiting(false);
      focusWanted.current = true;
    }, WAIT_LIMIT_MS);
    try {
      const out = await ask.mutateAsync(text);
      if (lineNo.current === id) {
        setZeroRows(out.zero_rows);
      } else if (fromBox) {
        // The server stored the line after the give-up: it is no longer waiting in the box, so the restored text goes
        // (unless the viewer has typed something new since).
        setDraft((d) => (d === text ? "" : d));
      }
    } catch (err) {
      if (lineNo.current === id) {
        setError(failureText(err));
        setZeroRows(false);
        if (fromBox) setDraft(text);
      }
    } finally {
      clearTimeout(timer);
      if (lineNo.current === id) {
        inFlight.current = false;
        onSending(null);
        setWaiting(false);
        focusWanted.current = true;
      }
    }
  }

  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    void send(draft, true);
  }

  async function onUndo() {
    if (undo.isPending || waiting) return;
    setError(null);
    try {
      await undo.mutateAsync();
      setZeroRows(false);
    } catch (err) {
      setError(failureText(err));
    }
  }

  async function onVerify() {
    const questionId = chat.verify_id;
    if (questionId === null || verifyBusy.current) return;
    verifyBusy.current = true;
    setVerifying(true);
    try {
      if (await verifyAssistant(queryClient, questionId)) setVerifiedHere(true);
    } catch {
      // A failed verify brings the button back and says nothing, as the Django page does.
    } finally {
      verifyBusy.current = false;
      setVerifying(false);
    }
  }

  const verified = chat.verified || verifiedHere;
  const chips = chat.chips;
  // The strip under the log is drawn only when it has something to show: an undo, a chip or a line to toggle.
  const showStrip = chat.can_undo || chips.length > 0 || chat.messages.length > 0;

  return (
    <div className="flex shrink-0 flex-col gap-2">
      {zeroRows ? (
        <p role="status" className="rounded-lg bg-amber-50 p-2 text-amber-800">
          {ZERO_ROWS_TEXT}
          {chat.can_undo ? ZERO_ROWS_UNDO_TEXT : ""}
        </p>
      ) : null}

      {chat.verify_id !== null ? (
        <div className="flex flex-wrap items-center gap-2">
          {verified ? (
            <span className="text-xs text-slate-500">{VERIFIED_TEXT}</span>
          ) : (
            <button
              type="button"
              onClick={() => void onVerify()}
              disabled={verifying}
              className="max-w-full break-words rounded-lg border border-violet-200 bg-surface px-3 py-1.5 text-left text-violet-800 hover:bg-violet-100 max-sm:min-h-11"
            >
              {VERIFY_TEXT}
            </button>
          )}
          <p className="text-xs text-slate-500">{VERIFY_HELP}</p>
        </div>
      ) : null}

      {error !== null ? (
        <p role="alert" className="rounded bg-red-50 p-2 text-sm text-red-700">
          {error}
        </p>
      ) : null}

      {showStrip ? (
        <div className="flex items-center gap-2 max-sm:flex-wrap">
          {chat.can_undo ? (
            <button
              type="button"
              onClick={() => void onUndo()}
              disabled={undo.isPending || waiting}
              title={undoTitle(chat.version_count)}
              className="shrink-0 rounded-lg px-2 py-1 text-xs text-slate-600 hover:bg-slate-50 max-sm:min-h-11"
            >
              {UNDO_TEXT}
            </button>
          ) : null}
          {chips.length > 0 ? (
            <ul
              aria-label="Санал болгох асуулт"
              className="flex min-w-0 flex-1 flex-nowrap gap-2 overflow-x-auto overflow-y-hidden py-0.5 [scrollbar-width:none] max-sm:flex-wrap"
            >
              {chips.map((chip, index) => (
                <li key={index} className="shrink-0">
                  <button
                    type="button"
                    onClick={() => void send(chip.text, false)}
                    disabled={waiting}
                    className="whitespace-nowrap rounded-full border border-slate-300 bg-surface px-3 py-1 text-xs text-slate-700 hover:bg-slate-50 max-sm:min-h-11"
                  >
                    {chip.label}
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <span className="flex-1" />
          )}
          {chat.messages.length > 0 ? (
            <button
              type="button"
              onClick={onToggleExpanded}
              aria-expanded={expanded}
              aria-controls="ws-chat-log"
              className="ml-auto shrink-0 rounded-lg px-2 py-1 text-xs text-slate-600 hover:bg-slate-50 max-sm:min-h-11"
            >
              {expanded ? "Яриа ▾" : "Яриа ▴"}
            </button>
          ) : null}
        </div>
      ) : null}

      <form
        onSubmit={onSubmit}
        className="flex items-center gap-2 rounded-xl border border-slate-300 bg-surface p-1.5 focus-within:border-violet-500"
      >
        <input
          ref={inputRef}
          type="text"
          name="q"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          maxLength={CHAT_MAX_LENGTH}
          required
          disabled={waiting}
          placeholder={CHAT_INPUT_PLACEHOLDER}
          aria-label={CHAT_INPUT_LABEL}
          className="min-w-0 flex-1 border-0 bg-transparent px-2 py-1.5 text-sm outline-none focus:ring-0 disabled:opacity-60 max-sm:min-h-11 max-sm:text-base"
        />
        <button
          type="submit"
          disabled={waiting}
          className="shrink-0 rounded-lg bg-violet-600 px-4 py-1.5 text-sm text-white hover:bg-violet-700 disabled:opacity-60 max-sm:min-h-11"
        >
          {SEND_TEXT}
        </button>
      </form>
    </div>
  );
}
