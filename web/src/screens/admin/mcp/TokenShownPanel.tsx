import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Modal } from "../../../widgets/Modal";

// The one-time raw token of a newly issued MCP token (docs/UI_RULES.md §6a). It is held only by the issue page while
// this panel is open: never in the URL, storage, the query cache or a log. The panel cannot be closed by Escape, an outside
// click or ✕; «Болсон» is the only way out, and the page clears the token when it calls onDone.

export interface TokenShownPanelProps {
  token: string;
  onDone: () => void;
}

const TITLE = "AI холболтын токен";
const NOTE = "Энэ токен зөвхөн нэг удаа харагдана. Одоо хуулж аваарай, дараа нь дахин харуулахгүй.";
const FALLBACK = "Хуулж чадсангүй, текстийг сонгож хуулна уу.";
const BUTTON =
  "min-h-11 rounded-lg border border-slate-300 bg-surface px-4 text-sm text-slate-800 hover:bg-slate-50 focus-visible:ring-2 focus-visible:ring-violet-600";
const PRIMARY =
  "min-h-11 rounded-lg bg-violet-600 px-4 text-sm font-medium text-white hover:bg-violet-700 focus-visible:ring-2 focus-visible:ring-violet-600";

export function TokenShownPanel({ token, onDone }: TokenShownPanelProps) {
  const tokenRef = useRef<HTMLElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const [copyFailed, setCopyFailed] = useState(false);

  // Focus starts on the panel, not on «Болсон», so an Enter key pressed by habit cannot dismiss the token.
  useEffect(() => {
    panelRef.current?.focus();
  }, []);

  // Tab and Shift+Tab stay inside the panel.
  const trapTab = (event: KeyboardEvent<HTMLDivElement>): void => {
    if (event.key !== "Tab" || !panelRef.current) return;
    const controls = Array.from(panelRef.current.querySelectorAll<HTMLButtonElement>("button"));
    const first = controls[0];
    const last = controls[controls.length - 1];
    if (!first || !last) return;
    const active = document.activeElement;
    if (event.shiftKey && (active === first || active === panelRef.current)) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
  };

  // Selects the token text so the user can copy it by hand.
  const selectToken = (): void => {
    const node = tokenRef.current;
    const selection = window.getSelection();
    if (!node || !selection) return;
    const range = document.createRange();
    range.selectNodeContents(node);
    selection.removeAllRanges();
    selection.addRange(range);
  };

  const copy = (): void => {
    const clipboard = typeof navigator !== "undefined" ? navigator.clipboard : undefined;
    if (!clipboard) {
      setCopyFailed(true);
      selectToken();
      return;
    }
    clipboard.writeText(token).then(
      () => setCopyFailed(false),
      () => {
        setCopyFailed(true);
        selectToken();
      },
    );
  };

  return (
    <Modal open onClose={() => undefined} closable={false} title={TITLE} width="max-w-md">
      <div ref={panelRef} tabIndex={-1} onKeyDown={trapTab} className="focus:outline-none">
        <p className="mb-3 text-sm text-slate-700">{NOTE}</p>
        <code
          ref={tokenRef}
          className="block select-all break-all rounded-lg border border-slate-300 bg-surface p-3 font-mono text-base text-slate-900"
        >
          {token}
        </code>
        {copyFailed ? (
          <p role="status" className="mt-3 text-sm text-red-600">
            {FALLBACK}
          </p>
        ) : null}
        <div className="mt-6 flex flex-wrap justify-end gap-2">
          <button type="button" onClick={copy} className={BUTTON}>
            Хуулах
          </button>
          <button type="button" onClick={onDone} className={PRIMARY}>
            Болсон
          </button>
        </div>
      </div>
    </Modal>
  );
}
