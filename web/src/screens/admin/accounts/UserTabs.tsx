import { useRef, type KeyboardEvent, type ReactNode } from "react";
import type { TabKey } from "./UserFormValues";

// The two tabs of the admin user form as an ARIA tablist. Arrow keys, Home and End move between the tabs (and move the
// focus); only the active tab is in the Tab order. A tab with an error shows a small red dot and, for a screen reader,
// the text «алдаа бий». Every tab's aria-controls points at the one shared tabpanel of the page (`${baseId}-panel`); a
// second panel would need a panel id per tab.

const INFO_TAB = "Хувийн мэдээлэл";
const RIGHTS_TAB = "Эрхүүд";
const TABLIST_LABEL = "Хэрэглэгчийн хэсгүүд";

export const TAB_KEYS: TabKey[] = ["info", "rights"];
export const TAB_LABELS: Record<TabKey, string> = { info: INFO_TAB, rights: RIGHTS_TAB };

export function UserTabs({
  active,
  errorTabs,
  onSelect,
  baseId,
}: {
  active: TabKey;
  errorTabs: Record<TabKey, boolean>;
  onSelect: (key: TabKey) => void;
  baseId: string;
}): ReactNode {
  const buttons = useRef<Partial<Record<TabKey, HTMLButtonElement | null>>>({});

  const onKeyDown = (event: KeyboardEvent, index: number) => {
    const last = TAB_KEYS.length - 1;
    let next: number | null = null;
    if (event.key === "ArrowRight") next = index === last ? 0 : index + 1;
    else if (event.key === "ArrowLeft") next = index === 0 ? last : index - 1;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = last;
    if (next === null) return;
    event.preventDefault();
    const key = TAB_KEYS[next];
    onSelect(key);
    buttons.current[key]?.focus();
  };

  return (
    <div role="tablist" aria-label={TABLIST_LABEL} className="flex gap-1 border-b border-slate-200">
      {TAB_KEYS.map((key, index) => {
        const on = key === active;
        return (
          <button
            key={key}
            ref={(el) => {
              buttons.current[key] = el;
            }}
            id={`${baseId}-tab-${key}`}
            type="button"
            role="tab"
            aria-selected={on}
            aria-controls={`${baseId}-panel`}
            tabIndex={on ? 0 : -1}
            onClick={() => onSelect(key)}
            onKeyDown={(event) => onKeyDown(event, index)}
            className={`min-h-11 px-4 text-sm hover:bg-slate-50 focus-visible:ring-2 focus-visible:ring-violet-600 ${
              on ? "border-b-2 border-violet-600 font-medium text-violet-700" : "text-slate-600"
            }`}
          >
            {TAB_LABELS[key]}
            {errorTabs[key] ? (
              <>
                <span data-testid="tab-error" aria-hidden="true" className="ml-2 inline-block h-2 w-2 rounded-full bg-red-600" />
                <span className="sr-only"> алдаа бий</span>
              </>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
