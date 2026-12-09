import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { AppLink } from "../lib/AppLink";
import { cn } from "../lib/utils";
import { NavIcon } from "./NavIcon";
import type { NavGroupData } from "./NavMenu";
import { getChoice, setChoice, type Choice } from "./theme";

// The phone menu (below sm). The desktop strip of drop-downs does not fit a phone: it made a second 44 px row under the
// bar and its panels hung off a scroll box. Here one button in the bar opens a full-height sheet from the left with
// every group as a labelled block of big rows (48 px, finger-sized), and the colour choice at the bottom.
// The sheet carries .fixed.inset-0.z-50, so motion.css locks the page behind it.

const THEMES: { value: Choice; label: string }[] = [
  { value: "light", label: "Цайвар" },
  { value: "dark", label: "Бараан" },
  { value: "auto", label: "Автомат" },
];

export function MobileNavButton({ onClick, open }: { onClick: () => void; open: boolean }) {
  return (
    <button
      type="button"
      aria-label="Цэс"
      aria-expanded={open}
      data-mobile-nav-open=""
      onClick={onClick}
      className="-ml-3 flex w-12 shrink-0 items-center justify-center text-white/80 hover:bg-white/10 hover:text-white sm:hidden"
    >
      <svg viewBox="0 0 20 20" width="22" height="22" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" aria-hidden="true">
        <path d="M3 5.5h14M3 10h14M3 14.5h14" />
      </svg>
    </button>
  );
}

export function MobileNavDrawer({ groups, onClose }: { groups: NavGroupData[]; onClose: () => void }) {
  const [theme, setTheme] = useState<Choice>(getChoice);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  // Portalled to <body>: the sticky header is its own z-40 stacking context, so inside it the sheet would sit under the
  // floating «Асуух» button (z-40, later in the page).
  return createPortal(
    <div data-mobile-nav className="fixed inset-0 z-50 sm:hidden">
      <button
        type="button"
        aria-label="Хаах"
        onClick={onClose}
        className="absolute inset-0 bg-slate-900/50 [animation:hr-fade_.15s_ease-out]"
      />
      <div
        role="dialog"
        aria-label="Цэс"
        // Closing on a link tap: the page changes under the sheet.
        onClick={(e) => {
          if (e.target instanceof Element && e.target.closest("a")) onClose();
        }}
        className="absolute inset-y-0 left-0 flex w-[85vw] max-w-sm flex-col bg-surface text-slate-800 shadow-2xl [animation:drawer-in_.18s_ease-out]"
      >
        <div className="flex h-14 shrink-0 items-center justify-between border-b border-slate-200 pl-4">
          <span className="font-semibold">Цэс</span>
          <button
            type="button"
            aria-label="Хаах"
            onClick={onClose}
            className="flex h-14 w-14 items-center justify-center text-slate-500 hover:text-slate-800"
          >
            <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" aria-hidden="true">
              <path d="M5 5l10 10M15 5L5 15" />
            </svg>
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-2 py-2">
          {groups.map((group) => (
            <section key={group.key} className="mb-2">
              {group.items.length > 1 ? (
                <h2 className="px-3 pb-1 pt-3 text-xs font-medium uppercase tracking-wide text-slate-500">{group.label}</h2>
              ) : null}
              {group.items.map((item, i) => (
                <div key={`${item.url}-${i}`}>
                  {item.section ? (
                    <p className="px-3 pb-1 pt-3 text-xs font-medium text-slate-500">{item.section}</p>
                  ) : null}
                  <AppLink
                    to={item.url}
                    aria-current={item.active ? "page" : undefined}
                    className={cn(
                      "flex min-h-12 items-center gap-3 rounded-lg px-3 text-base",
                      item.active ? "bg-violet-50 font-medium text-violet-700" : "text-slate-800 active:bg-slate-100",
                    )}
                  >
                    <NavIcon kind={item.icon} />
                    <span className="min-w-0 flex-1 truncate">{item.label}</span>
                    {item.badge ? (
                      <span className="rounded-full bg-amber-400 px-1.5 text-xs font-semibold text-slate-900">{item.badge}</span>
                    ) : null}
                  </AppLink>
                </div>
              ))}
            </section>
          ))}
        </div>
        <div className="shrink-0 border-t border-slate-200 p-3 pb-[max(.75rem,env(safe-area-inset-bottom))]">
          <p className="pb-2 text-xs font-medium text-slate-500">Өнгө</p>
          <div className="grid grid-cols-3 gap-2">
            {THEMES.map((t) => (
              <button
                key={t.value}
                type="button"
                data-theme-choice={t.value}
                aria-pressed={theme === t.value}
                onClick={() => {
                  setChoice(t.value);
                  setTheme(t.value);
                }}
                className={cn(
                  "min-h-11 rounded-lg border text-sm",
                  theme === t.value
                    ? "border-violet-600 bg-violet-50 font-medium text-violet-700"
                    : "border-slate-300 text-slate-700",
                )}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
