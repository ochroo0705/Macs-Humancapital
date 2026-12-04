import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Modal } from "../../../widgets/Modal";

// The one-time temporary password of a new or reset user (docs/UI_RULES.md §6a). The panel cannot be closed by Escape,
// an outside click or ✕: the password must be noted before it goes. «Болсон» is the only way out, and the page clears
// the password when it calls onDone. The password is never written to storage, the URL, document.title or the console.

export interface UserPasswordPanelProps {
  username: string;
  password: string;
  onDone: () => void;
}

const FALLBACK = "Хуулж чадсангүй, текстийг сонгож хуулна уу.";
const BUTTON =
  "min-h-11 rounded-lg border border-slate-300 bg-surface px-4 text-sm text-slate-800 hover:bg-slate-50 focus-visible:ring-2 focus-visible:ring-violet-600";
const PRIMARY =
  "min-h-11 rounded-lg bg-violet-600 px-4 text-sm font-medium text-white hover:bg-violet-700 focus-visible:ring-2 focus-visible:ring-violet-600";

export function UserPasswordPanel({ username, password, onDone }: UserPasswordPanelProps) {
  const passwordRef = useRef<HTMLElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  // The element that had focus before the panel opened; «Болсон» hands focus back to it.
  const returnFocusRef = useRef<HTMLElement | null>(null);
  const [copyFailed, setCopyFailed] = useState(false);

  // Focus starts on the panel itself, not on «Болсон», so an Enter key pressed by habit cannot dismiss the password.
  useEffect(() => {
    const active = document.activeElement;
    returnFocusRef.current = active instanceof HTMLElement ? active : null;
    panelRef.current?.focus();
  }, []);

  const done = (): void => {
    const back = returnFocusRef.current;
    if (back && back.isConnected) back.focus();
    onDone();
  };

  // Tab and Shift+Tab stay inside the panel: from the last control to the first, and back.
  const trapTab = (e: KeyboardEvent<HTMLDivElement>): void => {
    if (e.key !== "Tab" || !panelRef.current) return;
    const controls = Array.from(panelRef.current.querySelectorAll<HTMLButtonElement>("button"));
    const first = controls[0];
    const last = controls[controls.length - 1];
    if (!first || !last) return;
    const active = document.activeElement;
    if (e.shiftKey && (active === first || active === panelRef.current)) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && active === last) {
      e.preventDefault();
      first.focus();
    }
  };

  // Selects the password text so the user can copy it by hand.
  const selectPassword = (): void => {
    const node = passwordRef.current;
    if (!node) return;
    const selection = window.getSelection();
    if (!selection) return;
    const range = document.createRange();
    range.selectNodeContents(node);
    selection.removeAllRanges();
    selection.addRange(range);
  };

  const copy = (): void => {
    const clipboard = typeof navigator !== "undefined" ? navigator.clipboard : undefined;
    if (!clipboard) {
      setCopyFailed(true);
      selectPassword();
      return;
    }
    clipboard.writeText(password).then(
      () => setCopyFailed(false),
      () => {
        setCopyFailed(true);
        selectPassword();
      },
    );
  };

  return (
    <Modal open onClose={() => undefined} closable={false} title="Түр нууц үг" width="max-w-md">
      <div ref={panelRef} tabIndex={-1} onKeyDown={trapTab} className="focus:outline-none">
      <dl className="mb-4 space-y-2 text-sm">
        <div>
          <dt className="text-slate-500">Хэрэглэгчийн нэр</dt>
          <dd className="font-medium text-slate-900">{username}</dd>
        </div>
      </dl>
      <p className="mb-2 text-sm text-slate-700">Түр нууц үг</p>
      <code
        ref={passwordRef}
        className="block select-all break-all rounded-lg border border-slate-300 bg-slate-50 p-3 font-mono text-base text-slate-900"
      >
        {password}
      </code>
      <p className="mt-3 text-sm text-slate-600">
        Энэ нууц үг зөвхөн нэг удаа харагдана. Хэрэглэгч анх нэвтрэхдээ солино.
      </p>
      {copyFailed ? (
        <p role="status" className="mt-3 text-sm text-red-600">
          {FALLBACK}
        </p>
      ) : null}
      <div className="mt-6 flex flex-wrap justify-end gap-2">
        <button type="button" onClick={copy} className={BUTTON}>
          Хуулах
        </button>
        <button type="button" onClick={done} className={PRIMARY}>
          Болсон
        </button>
      </div>
      </div>
    </Modal>
  );
}
