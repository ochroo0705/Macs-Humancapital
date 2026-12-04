import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Outlet, useLocation } from "react-router";
import { useAdminHome } from "../../api/adminPanel";
import { Forbidden } from "../../routes/ErrorPage";
import { useMainWidth } from "../../shell/mainWidth";
import { useHeaderBottom } from "../../shell/useHeaderBottom";
import { AdminSidebar, currentLabel } from "./AdminSidebar";

// The frame of every /admin-app/ page: the navigation on the left (from lg, fixed under the app header) and the page on
// the right. Below lg the navigation is a block above the page that opens with a button naming the current screen and
// closes after a screen is picked (or with Escape). The groups come from the same request the home page uses (cached),
// so the pages add no request of their own. The column is always drawn from lg, so the page does not shift when the
// groups arrive: rows of grey while loading, a short line with a retry when the request failed.
// The frame runs the full width with the sidebar at the left edge; the page itself stays a readable width beside it.
const MAIN_WIDTH = "max-w-none px-4 lg:px-6";
const FALLBACK_TOP = 80; // px, until the header is measured

function SidebarSkeleton(): ReactNode {
  return (
    <div role="status" aria-label="Цэс ачаалж байна" className="space-y-2 px-1">
      {[0, 1, 2, 3, 4, 5, 6].map((i) => (
        <div key={i} className="h-8 animate-pulse rounded-lg bg-slate-100" />
      ))}
    </div>
  );
}

export function AdminLayout(): ReactNode {
  useMainWidth(MAIN_WIDTH);
  const query = useAdminHome();
  const { pathname } = useLocation();
  const headerBottom = useHeaderBottom();
  const top = headerBottom ?? FALLBACK_TOP;
  // The phone block closes when the address changes (a screen was picked): the open state is kept with its address.
  const [openAt, setOpenAt] = useState<string | null>(null);
  const open = openAt === pathname;
  const phoneButton = useRef<HTMLButtonElement>(null);

  // The bottom fade of the column shows only while there is more below the visible part.
  const column = useRef<HTMLElement>(null);
  const [more, setMore] = useState(false);
  const measureMore = useCallback(() => {
    const el = column.current;
    if (el) setMore(el.scrollHeight - el.scrollTop - el.clientHeight > 4);
  }, []);
  const groups = query.data?.groups;
  useEffect(() => {
    measureMore();
    window.addEventListener("resize", measureMore);
    return () => window.removeEventListener("resize", measureMore);
  }, [measureMore, groups]);

  // A viewer without any admin right is refused on this one request: the forbidden screen for every admin address.
  if (query.isError && (query.error as { status?: number } | null)?.status === 403) return <Forbidden />;

  const onPhoneKeyDown = (event: KeyboardEvent) => {
    if (event.key === "Escape" && open) {
      setOpenAt(null);
      phoneButton.current?.focus();
    }
  };
  const here = groups ? currentLabel(groups, pathname) : null;

  return (
    <div className="lg:flex lg:items-start lg:gap-8">
      {groups !== undefined ? (
        <div className="mb-4 lg:hidden" onKeyDown={onPhoneKeyDown}>
          <button
            ref={phoneButton}
            type="button"
            aria-expanded={open}
            aria-controls="admin-nav-phone"
            onClick={() => setOpenAt(open ? null : pathname)}
            className="flex min-h-11 w-full items-center justify-between gap-2 rounded-lg border border-slate-300 bg-surface px-4 text-left text-sm font-medium text-slate-800 hover:bg-slate-50 focus-visible:ring-2 focus-visible:ring-violet-600"
          >
            <span className="min-w-0 truncate">Админ цэс{here ? ` · ${here}` : ""}</span>
            <svg
              viewBox="0 0 20 20"
              width="16"
              height="16"
              fill="none"
              stroke="currentColor"
              strokeWidth={1.8}
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
              className={open ? "shrink-0 rotate-180" : "shrink-0"}
            >
              <path d="M5 8l5 5 5-5" />
            </svg>
          </button>
          {open ? (
            <div id="admin-nav-phone" className="mt-2 rounded-xl border border-slate-200 bg-surface p-2">
              <AdminSidebar groups={groups} idPrefix="admin-nav-phone-group" collapsible />
            </div>
          ) : null}
        </div>
      ) : null}
      {/* An empty column keeps the room; the menu itself is fixed to the window (left stays at its place in the row). A
          sticky menu left with the page whenever the page was short, since sticky cannot leave its parent's height. */}
      <div className="hidden w-60 shrink-0 lg:block">
      <div className="relative w-60" style={{ position: "fixed", top }}>
        <aside
          id="admin-nav"
          ref={column}
          onScroll={measureMore}
          style={{ maxHeight: `calc(100vh - ${top + 16}px)` }}
          className="overflow-y-auto overscroll-contain rounded-xl border border-slate-200 bg-surface p-2"
        >
          {groups !== undefined ? (
            <AdminSidebar groups={groups} idPrefix="admin-nav-group" />
          ) : query.isError ? (
            <div className="space-y-2 px-3 text-sm text-slate-700">
              <p>Цэсийг ачаалж чадсангүй.</p>
              <button
                type="button"
                onClick={() => void query.refetch()}
                className="min-h-9 rounded-lg border border-slate-300 bg-surface px-3 hover:bg-slate-50 focus-visible:ring-2 focus-visible:ring-violet-600"
              >
                Дахин оролдох
              </button>
            </div>
          ) : (
            <SidebarSkeleton />
          )}
        </aside>
        {more ? (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-px bottom-px h-8 rounded-b-xl bg-gradient-to-t from-surface to-transparent"
          />
        ) : null}
      </div>
      </div>
      <div className="min-w-0 max-w-6xl flex-1">
        <Outlet />
      </div>
    </div>
  );
}
