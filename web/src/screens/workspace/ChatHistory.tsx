import { useEffect, useRef, useState } from "react";
import type { WorkspaceChatOut } from "../../api/assistantWorkspace";
import { cn } from "../../lib/utils";
import { ChatBox } from "./ChatBox";

// Port of the chat pane of app/assistant/templates/assistant/_ws_chat.html: the stored lines and the folded SQL, then the
// question box (ChatBox). The viewer's lines to the right, the assistant's to the left, each with a spoken «Та:» /
// «Туслах:» in front (screen readers only). While a line is on its way the sent line and a «working» line are added to
// the end of the log. The log is max-h-24 collapsed and max-h-72 expanded (the dock's `expanded`); the SQL is folded under
// «Дэлгэрэнгүй» and «SQL харах», drawn only when expanded. Line text and SQL are React text, never HTML.
const EMPTY_TEXT = "Асуулт бичиж хүснэгтээ өөрчилнө үү.";
const WORKING_TEXT = "Боловсруулж байна…";

export function ChatHistory({
  chat,
  tab,
  expanded,
  onToggleExpanded,
}: {
  chat: WorkspaceChatOut;
  tab: { id: number };
  expanded: boolean;
  onToggleExpanded: () => void;
}) {
  // The line on its way (trimmed), or null when none is.
  const [sent, setSent] = useState<string | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  // Like Django's #ws-chat-log: the log opens at its newest line (the bottom). It runs again when a line is added or sent,
  // and when the dock opens or closes.
  useEffect(() => {
    const log = logRef.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [chat.messages.length, sent, expanded]);
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2 text-sm">
      <div
        ref={logRef}
        id="ws-chat-log"
        role="log"
        aria-live="polite"
        className={cn(
          "flex min-h-[3rem] shrink flex-col gap-2 overflow-y-auto overscroll-contain empty:hidden",
          expanded ? "max-h-72" : "max-h-24",
        )}
      >
        {chat.messages.map((message, index) => {
          const isUser = message.role === "user";
          return (
            <div key={index} className={cn("flex", isUser ? "justify-end" : "justify-start")}>
              <p
                className={cn(
                  "max-w-[85%] break-words rounded-lg px-3 py-2 text-slate-800",
                  isUser ? "bg-slate-200" : "bg-slate-100",
                )}
              >
                <span className="sr-only">{isUser ? "Та: " : "Туслах: "}</span>
                {message.text}
              </p>
            </div>
          );
        })}
        {sent !== null ? (
          <>
            <div className="flex justify-end">
              <p className="max-w-[85%] break-words rounded-lg bg-slate-200 px-3 py-2 text-slate-800">
                <span className="sr-only">Та: </span>
                {sent}
              </p>
            </div>
            <div className="flex justify-start">
              <p className="flex max-w-[85%] items-center gap-2 rounded-lg bg-slate-100 px-3 py-2 text-slate-600">
                <svg
                  aria-hidden="true"
                  className="h-4 w-4 shrink-0 animate-spin"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={3}
                >
                  <path d="M12 3a9 9 0 1 0 9 9" strokeLinecap="round" />
                </svg>
                <span className="sr-only">Туслах: </span>
                {WORKING_TEXT}
              </p>
            </div>
          </>
        ) : null}
        {chat.messages.length === 0 && sent === null ? <p className="sr-only">{EMPTY_TEXT}</p> : null}
      </div>

      {expanded && chat.sql ? (
        <details className="shrink-0 rounded-lg">
          <summary className="cursor-pointer select-none rounded-lg px-2 py-1 text-xs text-slate-600 hover:bg-slate-50 max-sm:min-h-11">
            Дэлгэрэнгүй
          </summary>
          <p className="mt-1 text-xs text-slate-500">
            Шинэ асуулт хүснэгтийн шүүлтүүр, эрэмбэ, баганын сонголтыг анхны байдалд нь оруулна.
          </p>
          <details className="mt-1">
            <summary className="cursor-pointer select-none text-xs text-slate-500 max-sm:min-h-11">SQL харах</summary>
            <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-line break-words bg-slate-50 p-2 font-mono text-xs">
              {chat.sql}
            </pre>
          </details>
        </details>
      ) : null}

      <ChatBox tab={tab} chat={chat} onSending={setSent} expanded={expanded} onToggleExpanded={onToggleExpanded} />
    </div>
  );
}
