import type { ReactNode, RefObject } from "react";
import { useRef } from "react";
import { useDock } from "./dock/useDock";
import type { ResizeHandle } from "./dock/geometry";

// The chat dock of the workspace: a card at the bottom of the screen that can be dragged by its grip and resized from its
// edges (docs/UI_RULES.md §4d «Chat dock»). The markup and classes are those of workspace.html (#ws-chat-pane); the
// behaviour is useDock. The dock only reflects `expanded` (data-expanded); the «Яриа» toggle lives in the chat strip.

const GRIP_LABEL =
  "Чатыг зөөх. Сумаар шилжүүлнэ, Shift ба сумаар хэмжээг өөрчилнө, Home дарвал анхны байрлал руу буцна.";
const GRIP_TITLE = "Чатыг зөөх (давхар товшвол анхны байрлал)";
const HANDLES: readonly ResizeHandle[] = ["n", "w", "e", "nw", "ne"];

export type ChatDockProps = {
  children: ReactNode;
  expanded: boolean;
  // Called on every layout change of the dock, so the page can refit the space under the table.
  onLayout?: () => void;
  // The page's own ref to the dock element (the page refits the space under the table with it).
  dockRef?: RefObject<HTMLElement | null>;
};

const NO_LAYOUT = () => undefined;

export function ChatDock({ children, expanded, onLayout = NO_LAYOUT, dockRef }: ChatDockProps) {
  const ref = useRef<HTMLElement>(null);
  const setRef = (el: HTMLElement | null) => {
    ref.current = el;
    if (dockRef) dockRef.current = el;
  };
  const dock = useDock(ref, onLayout);
  return (
    <aside
      id="ws-chat-pane"
      aria-label="Чат"
      ref={setRef}
      data-expanded={expanded ? "" : undefined}
      className="group/dock fixed bottom-4 flex flex-col left-1/2 z-30 print:hidden max-h-[70vh] w-[min(48rem,calc(100vw-2rem))] -translate-x-1/2 overflow-hidden rounded-2xl border border-slate-200 bg-surface p-3 shadow-xl"
    >
      <button
        type="button"
        data-ws-dock-grip=""
        aria-label={GRIP_LABEL}
        title={GRIP_TITLE}
        className="ws-dock-grip"
        onPointerDown={dock.grip.onPointerDown}
        onKeyDown={dock.grip.onKeyDown}
        onDoubleClick={dock.grip.onDoubleClick}
      >
        <span aria-hidden="true" />
      </button>
      {HANDLES.map((name) => (
        <span
          key={name}
          aria-hidden="true"
          data-ws-dock-resize={name}
          className={`ws-dock-handle ws-dock-handle-${name}`}
          onPointerDown={dock.handle(name).onPointerDown}
        />
      ))}
      {children}
    </aside>
  );
}
