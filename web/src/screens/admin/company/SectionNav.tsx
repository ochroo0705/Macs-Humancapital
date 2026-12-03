import { useEffect, useState, type ReactNode } from "react";
import { cn } from "../../../lib/utils";

// The section jump of the company settings page. On a wide screen (lg and up) it is a sticky vertical list to the left
// of the form. On a phone it is one row of chips. Both layouts stick under the page header: the top comes from the
// CSS variable --company-nav-top, which the page sets from the header's measured height (never a fixed class, since a
// phone header wraps). The row scrolls sideways inside itself with its own scrollbar hidden, so the page itself never
// scrolls sideways. Each section is a 44 px button. The section on the page is marked with aria-current="true".
// The page passes the sections in form order and the key of the section in view (or the one just jumped to).

export interface SectionNavProps {
  sections: { key: string; title: string }[];
  activeKey: string;
  onJump: (key: string) => void;
}

const NAV = "sticky z-10 -mx-4 bg-surface px-4 py-2 lg:z-0 lg:m-0 lg:w-56 lg:shrink-0 lg:p-0";
// Used until the page has measured the header (no header: the 56 px bar of the desktop frame plus a margin).
const NAV_TOP = { top: "var(--company-nav-top, 4rem)" };
// The name of the list for screen readers («Хэсгүүд»: the sections).
const NAV_LABEL = "Хэсгүүд";
const LIST = "flex gap-2 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden lg:flex-col lg:overflow-visible";
const BUTTON_BASE =
  "min-h-11 shrink-0 whitespace-nowrap rounded-full border px-4 text-sm focus-visible:ring-2 focus-visible:ring-violet-600 lg:w-full lg:rounded-lg lg:text-left";
const BUTTON_ON = "border-violet-600 bg-violet-600 text-white";
const BUTTON_OFF = "border-slate-300 bg-surface text-slate-800 hover:bg-slate-50";

// The layout the list is drawn in, as a data attribute: "list" from 1024 px up (the lg breakpoint), "chips" below.
// The CSS draws the layout; this only reports which one is on, for the tests and the browser check.
const WIDE_QUERY = "(min-width: 1024px)";
function isWide(): boolean {
  if (typeof window.matchMedia === "function") return window.matchMedia(WIDE_QUERY).matches;
  return window.innerWidth >= 1024;
}
function useWide(): boolean {
  const [wide, setWide] = useState(isWide);
  useEffect(() => {
    const update = () => setWide(isWide());
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);
  return wide;
}

export function SectionNav({ sections, activeKey, onJump }: SectionNavProps): ReactNode {
  const wide = useWide();
  return (
    <nav className={NAV} style={NAV_TOP} aria-label={NAV_LABEL} data-layout={wide ? "list" : "chips"}>
      <ul className={LIST}>
        {sections.map((section) => {
          const active = section.key === activeKey;
          return (
            <li key={section.key} className="contents lg:block">
              <button
                type="button"
                aria-current={active ? "true" : undefined}
                onClick={() => onJump(section.key)}
                className={cn(BUTTON_BASE, active ? BUTTON_ON : BUTTON_OFF)}
              >
                {section.title}
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
