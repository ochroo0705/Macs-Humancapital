import type { ReactNode } from "react";
import { cn } from "../lib/utils";

// The one checkbox and the one on/off switch of the app (docs/UI_RULES.md §2g). The native <input> stays in the
// row, visually hidden, so keyboard (Tab, space), screen readers and form posts work as they do for any checkbox.
// The look is drawn beside it: a box (Checkbox) or a track (Toggle), with the brand colour when on and a violet
// focus ring when the keyboard is on it. The whole row is the click target and is at least 44 px high (min-h-11).

export interface CheckboxProps {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: ReactNode;
  disabled?: boolean;
  id?: string;
  // The accessible name when the visible label is not the whole story. Unset: the label text is the name.
  ariaLabel?: string;
}

const ROW = "flex min-h-11 items-center gap-3 rounded-lg px-1 text-sm text-slate-800 select-none";
const ROW_ENABLED = "cursor-pointer hover:bg-slate-50";
const ROW_DISABLED = "cursor-not-allowed text-slate-400";
const HIDDEN_INPUT = "peer sr-only";

// peer-* reaches only the following siblings of the input, so each state is set on a sibling span.
// The check mark uses the box's text colour (transparent while unchecked, white when checked).
const BOX_BASE =
  "flex h-5 w-5 shrink-0 items-center justify-center rounded border border-slate-300 bg-surface text-transparent transition-colors";
const BOX_ON = "peer-checked:border-violet-600 peer-checked:bg-violet-600 peer-checked:text-white";
const TRACK_BASE =
  "relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border border-slate-300 bg-slate-200 transition-colors";
const TRACK_ON = "peer-checked:border-violet-600 peer-checked:bg-violet-600 peer-checked:[&>span]:translate-x-5";
const FOCUS = "peer-focus-visible:ring-2 peer-focus-visible:ring-violet-600";

function CheckMark(): ReactNode {
  return (
    <svg viewBox="0 0 12 12" aria-hidden="true" className="h-3 w-3" fill="none">
      <path d="M2.5 6.2 5 8.5 9.5 3.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

// The `if (!disabled)` guard in each onChange is deliberate: browsers never fire change on a disabled input, but
// jsdom still does when its label is clicked, and the guard keeps the rule ("disabled ignores clicks") true in both.
export function Checkbox({ checked, onChange, label, disabled = false, id, ariaLabel }: CheckboxProps): ReactNode {
  return (
    <label className={cn(ROW, disabled ? ROW_DISABLED : ROW_ENABLED)}>
      <input
        type="checkbox"
        id={id}
        aria-label={ariaLabel}
        checked={checked}
        disabled={disabled}
        onChange={(e) => {
          if (!disabled) onChange(e.target.checked);
        }}
        className={HIDDEN_INPUT}
      />
      <span className={cn(BOX_BASE, BOX_ON, FOCUS, disabled && "opacity-60")}>
        <CheckMark />
      </span>
      <span>{label}</span>
    </label>
  );
}

export function Toggle({ checked, onChange, label, disabled = false, id, ariaLabel }: CheckboxProps): ReactNode {
  return (
    <label className={cn(ROW, disabled ? ROW_DISABLED : ROW_ENABLED)}>
      <input
        type="checkbox"
        role="switch"
        id={id}
        aria-label={ariaLabel}
        aria-checked={checked}
        checked={checked}
        disabled={disabled}
        onChange={(e) => {
          if (!disabled) onChange(e.target.checked);
        }}
        className={HIDDEN_INPUT}
      />
      <span className={cn(TRACK_BASE, TRACK_ON, FOCUS, disabled && "opacity-60")}>
        <span
          aria-hidden="true"
          className="ml-0.5 inline-block h-4 w-4 rounded-full bg-surface shadow transition-transform"
        />
      </span>
      <span>{label}</span>
    </label>
  );
}
