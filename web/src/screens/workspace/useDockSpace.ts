import { useCallback, useEffect } from "react";
import type { RefObject } from "react";

// Port of fitDockSpace in app/static/js/workspace.js. The frame that holds the table gets blank space at its end as tall
// as the dock, while the dock sits at the bottom of the window, so the last row stops just above the dock. A dock the
// viewer moved up floats over the table and needs no space. Refits on the dock's size (a ResizeObserver), on a window
// resize, and on refit() (the dock's onLayout, and the page when the table is replaced). When the table's frame is not
// mounted (the chart view, or a status line only) the element `fallbackRef` holds gets the space instead.

const BOTTOM_SLACK = 48; // px: the dock counts as at the bottom within this distance of the window bottom
const GAP = 16; // px: the space past the dock's top edge, as the Django script adds

export function useDockSpace(
  dockRef: RefObject<HTMLElement | null>,
  frameRef: RefObject<HTMLElement | null>,
  fallbackRef?: RefObject<HTMLElement | null>,
): { refit(): void } {
  const refit = useCallback(() => {
    const dock = dockRef.current;
    const frame = frameRef.current;
    const fallback = fallbackRef?.current ?? null;
    // The space goes to the frame when it is mounted, else to the fallback. Only one of them holds it at a time.
    const target = frame ?? fallback;
    if (!dock || !target) return;
    const rect = dock.getBoundingClientRect();
    const atBottom = rect.bottom >= window.innerHeight - BOTTOM_SLACK;
    target.style.paddingBottom = atBottom ? `${Math.ceil(window.innerHeight - rect.top + GAP)}px` : "0px";
    if (frame && fallback) fallback.style.paddingBottom = "";
  }, [dockRef, frameRef, fallbackRef]);

  useEffect(() => {
    refit();
    const dock = dockRef.current;
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => refit());
    if (dock) observer?.observe(dock);
    window.addEventListener("resize", refit);
    return () => {
      window.removeEventListener("resize", refit);
      observer?.disconnect();
    };
  }, [dockRef, frameRef, refit]);

  return { refit };
}
