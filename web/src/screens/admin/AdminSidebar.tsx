import { useEffect, useRef, useState, type ReactNode } from "react";
import { useLocation } from "react-router";
import type { AdminHomeOut } from "../../api/adminPanel";
import { AppLink } from "../../lib/AppLink";

// The navigation of the admin section: every group and screen the viewer may open. AdminLayout draws it twice: as a
// fixed column from lg (every group open) and as a block above the page below lg (`collapsible`: only the group of the
// current screen is open, the others open with their heading). A screen that still opens in Django admin is a plain
// link with the «Django» tag (a full page load).

const HOME_URL = "/admin-app/";
// 44 px rows on touch, 36 px with a pointer wide enough for the column (lg). The outline is drawn inside the row, so the
// scrolling column never clips it. Rows carry no counts (counts belong to the list pages). Colours are the shared
// scales, which the dark theme remaps, so no dark: classes are needed.
const LINK_BASE =
  "flex min-h-11 items-center justify-between gap-2 rounded-lg px-3 py-1.5 text-sm leading-snug transition-colors duration-150 focus-visible:outline-offset-[-2px] lg:min-h-9";
const LINK_OFF = `${LINK_BASE} text-slate-700 hover:bg-slate-100`;
const LINK_ON = `${LINK_BASE} bg-violet-50 font-medium text-violet-700 shadow-[inset_2px_0_0_currentColor]`;
// Group headings: sentence case, no icon, no line above. Groups are separated by space (mt-6), not by borders.
const GROUP_GAP = "mt-6";
const HEADING = "px-3 text-xs font-medium text-slate-500";

const DJANGO_NOTE = "Django админ дээр нээгдэнэ";

// A screen is current when the address is its own address or below it (its form pages: /admin-app/users/12/).
export function isCurrent(pathname: string, url: string): boolean {
  const here = pathname.endsWith("/") ? pathname : `${pathname}/`;
  return here === url || here.startsWith(url);
}

// The label of the current screen, or null on the home address or an address the menu does not list.
export function currentLabel(groups: AdminHomeOut["groups"], pathname: string): string | null {
  for (const group of groups) {
    for (const tile of group.tiles) {
      if (!tile.external && isCurrent(pathname, tile.url)) return tile.label;
    }
  }
  return null;
}

interface SidebarProps {
  groups: AdminHomeOut["groups"];
  // Keeps the ids apart when the navigation is drawn twice (the phone block and the fixed column).
  idPrefix: string;
  collapsible?: boolean;
}

export function AdminSidebar({ groups, idPrefix, collapsible = false }: SidebarProps): ReactNode {
  const { pathname } = useLocation();
  const root = useRef<HTMLElement>(null);
  const onHome = pathname === HOME_URL || pathname === HOME_URL.slice(0, -1);

  // The groups that are open (collapsible mode): the one holding the current screen, from the start.
  const [open, setOpen] = useState<Set<string>>(
    () =>
      new Set(groups.filter((g) => g.tiles.some((t) => !t.external && isCurrent(pathname, t.url))).map((g) => g.label)),
  );
  const toggle = (label: string) =>
    setOpen((previous) => {
      const next = new Set(previous);
      if (next.has(label)) next.delete(label);
      else next.add(label);
      return next;
    });

  // The current row is brought into view in the scrolling column when the screen changes (it may be far down the list).
  useEffect(() => {
    const current = root.current?.querySelector('[aria-current="page"]') as HTMLElement | null;
    current?.scrollIntoView?.({ block: "nearest" });
  }, [pathname]);

  return (
    <nav ref={root} aria-label="Админ хэсгийн цэс">
      <AppLink to={HOME_URL} className={onHome ? LINK_ON : LINK_OFF} aria-current={onHome ? "page" : undefined}>
        <span>Нүүр</span>
      </AppLink>
      {groups.map((group, index) => {
        // An index, not the label: an id with spaces would read as several ids in aria-labelledby.
        const headingId = `${idPrefix}-${index}`;
        const listId = `${headingId}-list`;
        const isOpen = !collapsible || open.has(group.label);
        return (
          <div key={group.label} className={GROUP_GAP}>
            {collapsible ? (
              <button
                type="button"
                id={headingId}
                aria-expanded={isOpen}
                aria-controls={listId}
                onClick={() => toggle(group.label)}
                className={`flex min-h-11 w-full items-center justify-between gap-2 mb-1 rounded-lg text-left ${HEADING} transition-colors duration-150 hover:bg-slate-100 focus-visible:outline-offset-[-2px]`}
              >
                <span>{group.label}</span>
                <svg
                  viewBox="0 0 20 20"
                  width="14"
                  height="14"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={1.6}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                  className={isOpen ? "rotate-180" : ""}
                >
                  <path d="M5 8l5 5 5-5" />
                </svg>
              </button>
            ) : (
              <p id={headingId} className={`${HEADING} pb-1`}>
                {group.label}
              </p>
            )}
            {isOpen ? (
              <ul id={listId} aria-labelledby={headingId} className="space-y-0.5">
                {group.tiles.map((tile) => {
                  const body = (
                    <>
                      <span className="min-w-0 break-words">
                        {tile.label}
                        {tile.external ? (
                          <>
                            <span
                              aria-hidden="true"
                              title={DJANGO_NOTE}
                              className="ml-2 rounded border border-slate-300 bg-surface px-1.5 py-0.5 text-xs font-normal text-slate-500"
                            >
                              Django
                            </span>
                            <span className="sr-only"> ({DJANGO_NOTE})</span>
                          </>
                        ) : null}
                      </span>
                    </>
                  );
                  if (tile.external) {
                    return (
                      <li key={tile.url}>
                        <a href={tile.url} className={LINK_OFF}>
                          {body}
                        </a>
                      </li>
                    );
                  }
                  const on = isCurrent(pathname, tile.url);
                  return (
                    <li key={tile.url}>
                      <AppLink to={tile.url} className={on ? LINK_ON : LINK_OFF} aria-current={on ? "page" : undefined}>
                        {body}
                      </AppLink>
                    </li>
                  );
                })}
              </ul>
            ) : null}
          </div>
        );
      })}
    </nav>
  );
}
