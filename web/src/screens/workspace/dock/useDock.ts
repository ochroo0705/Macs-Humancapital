import { useCallback, useEffect, useLayoutEffect, useMemo, useRef } from "react";
import type { KeyboardEvent as ReactKeyboardEvent, PointerEvent as ReactPointerEvent, RefObject } from "react";
import { MARGIN, MIN_VIEWPORT, clampRect, keyRect, resizeRect, snapRect } from "./geometry";
import type { Rect, ResizeHandle } from "./geometry";
import { forgetPlace, readPlace, writePlace } from "./place";

// The DOM wiring of app/static/js/dock.js for one element (the chat dock). The place is written as inline left, top and
// width (and height once resized); a move is a CSS translate until release; the attributes data-moved, data-sized,
// data-dragging and data-settling are the same ones the Django script sets, so the same CSS applies.

const SETTLE_MS = 260; // longer than the CSS settle transition (240 ms), so it never cuts it short

type Viewport = { vw: number; vh: number; topMin: number };

// The module globals of dock.js, held per dock.
type DockState = {
  settleTimer: ReturnType<typeof setTimeout> | undefined;
  lastRect: Rect | null; // the place last written; the dock is on its way there while it settles
  sized: boolean; // the viewer has resized the dock: its height is fixed too
  stopGesture: (() => void) | null;
};

export type DockGrip = {
  onPointerDown: (event: ReactPointerEvent<HTMLElement>) => void;
  onKeyDown: (event: ReactKeyboardEvent<HTMLElement>) => void;
  onDoubleClick: () => void;
};

export type DockHandle = { onPointerDown: (event: ReactPointerEvent<HTMLElement>) => void };

export type UseDock = {
  grip: DockGrip;
  handle: (name: ResizeHandle) => DockHandle;
  reset: () => void;
};

function movable(): boolean {
  return window.innerWidth >= MIN_VIEWPORT;
}

function reduced(): boolean {
  return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
}

function currentRect(el: HTMLElement): Rect {
  const r = el.getBoundingClientRect();
  return { left: r.left, top: r.top, width: r.width, height: r.height };
}

// The viewport, and the dock's top limit: the bottom of the app's top bar plus MARGIN, measured each time (the bar can
// wrap). No bar: just MARGIN.
function viewport(): Viewport {
  const bar = document.querySelector("[data-app-header]");
  const barBottom = bar ? Math.max(0, bar.getBoundingClientRect().bottom) : 0;
  return { vw: window.innerWidth, vh: window.innerHeight, topMin: MARGIN + barBottom };
}

// Writes the rect as the dock's own place: top-left anchored, no centring transform, a fixed width, and a fixed height
// only once the viewer has resized it.
function apply(el: HTMLElement, rect: Rect, s: DockState): void {
  s.lastRect = rect;
  el.style.translate = "none";
  el.style.transform = "none";
  el.style.bottom = "auto";
  el.style.left = `${rect.left}px`;
  el.style.top = `${rect.top}px`;
  el.style.width = `${rect.width}px`;
  if (s.sized) {
    el.style.height = `${rect.height}px`;
    el.setAttribute("data-sized", "");
  } else {
    el.style.height = "";
    el.removeAttribute("data-sized");
  }
  el.setAttribute("data-moved", "");
}

// Back to the CSS place: no inline place, no sized flag.
function clear(el: HTMLElement, s: DockState): void {
  el.style.translate = "";
  el.style.transform = "";
  el.style.bottom = "";
  el.style.left = "";
  el.style.top = "";
  el.style.width = "";
  el.style.height = "";
  el.removeAttribute("data-sized");
  el.removeAttribute("data-moved");
  s.sized = false;
}

// Runs change() with the settle transition on, then takes it off again. Without motion it just runs change().
function settle(el: HTMLElement, s: DockState, change: () => void, layout: () => void): void {
  if (reduced()) {
    change();
    layout();
    return;
  }
  el.setAttribute("data-settling", "");
  change();
  clearTimeout(s.settleTimer);
  s.settleTimer = setTimeout(() => {
    el.removeAttribute("data-settling");
    layout();
  }, SETTLE_MS);
}

function save(rect: Rect, s: DockState): void {
  writePlace({ left: rect.left, top: rect.top, width: rect.width, height: rect.height, sized: s.sized });
}

function moveGesture(start: Rect, dx: number, dy: number, v: Viewport): Rect {
  return clampRect({ left: start.left + dx, top: start.top + dy, width: start.width, height: start.height }, v.vw, v.vh, v.topMin);
}

function resizeGesture(name: ResizeHandle) {
  return (start: Rect, dx: number, dy: number, v: Viewport): Rect =>
    resizeRect(start, name, dx, dy, v.vw, v.vh, v.topMin);
}

// One pointer gesture on the grip (move) or a handle (resize). `compute` gives the rect for the pointer offset.
function startGesture(
  event: ReactPointerEvent<HTMLElement>,
  el: HTMLElement,
  s: DockState,
  layout: () => void,
  compute: (start: Rect, dx: number, dy: number, v: Viewport) => Rect,
  resizing: boolean,
): void {
  if (event.button !== 0 || !movable()) return;
  event.preventDefault();
  s.stopGesture?.(); // a gesture that is still open (a second pointer) is ended first, so no listener is left behind
  // A reset or step still settling must not run its end (it would clear the place this gesture is about to write).
  clearTimeout(s.settleTimer);
  s.settleTimer = undefined;
  if (resizing) s.sized = true;
  const start = currentRect(el);
  const originX = event.clientX;
  const originY = event.clientY;
  const target = event.currentTarget;
  apply(el, start, s); // from the CSS place to the same place, written out: no jump
  el.removeAttribute("data-settling");
  el.setAttribute("data-dragging", "");
  if (target.setPointerCapture) target.setPointerCapture(event.pointerId);
  let latest = start;
  let frame = 0;

  const onMove = (e: PointerEvent) => {
    const v = viewport();
    latest = compute(start, e.clientX - originX, e.clientY - originY, v);
    if (resizing) apply(el, latest, s);
    else {
      // A plain move is only a translate (no layout per pointer move); left and top are written once on release.
      s.lastRect = latest;
      el.style.translate = `${latest.left - start.left}px ${latest.top - start.top}px`;
    }
    // The space under the table follows the dock while it moves, one refit per frame.
    if (!frame) {
      frame = requestAnimationFrame(() => {
        frame = 0;
        layout();
      });
    }
  };

  const stop = () => {
    target.removeEventListener("pointermove", onMove);
    target.removeEventListener("pointerup", finish);
    target.removeEventListener("pointercancel", finish);
    target.removeEventListener("lostpointercapture", finish);
    if (frame) cancelAnimationFrame(frame);
    frame = 0;
    if (s.stopGesture === stop) s.stopGesture = null;
  };

  const finish = () => {
    stop();
    el.removeAttribute("data-dragging");
    const v = viewport();
    if (!resizing) {
      apply(el, latest, s); // translate off, left and top on, in one step: no visible jump
      void el.offsetWidth; // drawn once as it is, so the settle transition starts here
    }
    const rest = clampRect(snapRect(latest, v.vw, v.vh, v.topMin), v.vw, v.vh, v.topMin);
    settle(el, s, () => apply(el, rest, s), layout);
    save(rest, s);
  };

  s.stopGesture = stop;
  target.addEventListener("pointermove", onMove);
  target.addEventListener("pointerup", finish);
  target.addEventListener("pointercancel", finish);
  // Capture lost without a pointerup (the browser took it back): the gesture ends here too.
  target.addEventListener("lostpointercapture", finish);
}

// Back to the CSS place: the dock slides there, then the inline place is dropped.
function resetPlace(el: HTMLElement, s: DockState, layout: () => void): void {
  if (!el.hasAttribute("data-moved")) return;
  forgetPlace();
  if (reduced()) {
    clear(el, s);
    layout();
    return;
  }
  const from = currentRect(el);
  clear(el, s);
  const home = currentRect(el); // where the CSS puts it
  apply(el, from, s);
  void el.offsetWidth; // the written place must be drawn once, so the transition has a start
  settle(el, s, () => apply(el, home, s), layout);
  clearTimeout(s.settleTimer);
  s.settleTimer = setTimeout(() => {
    el.removeAttribute("data-settling");
    clear(el, s);
    layout();
  }, SETTLE_MS);
}

function onKey(event: ReactKeyboardEvent<HTMLElement>, el: HTMLElement, s: DockState, layout: () => void): void {
  if (!movable()) return;
  if (event.key === "Home") {
    event.preventDefault();
    resetPlace(el, s, layout);
    return;
  }
  const v = viewport();
  // While a step is still settling the dock is part way there: the next step starts from where it is going.
  const from = el.hasAttribute("data-settling") && s.lastRect ? s.lastRect : currentRect(el);
  const next = keyRect(from, event.key, event.shiftKey, event.altKey, v.vw, v.vh, v.topMin);
  if (!next) return;
  event.preventDefault();
  if (!el.hasAttribute("data-moved")) {
    apply(el, from, s); // the first step turns the CSS place into a written one at once (no slide)
    void el.offsetWidth;
  }
  if (event.shiftKey) s.sized = true;
  settle(el, s, () => apply(el, next, s), layout);
  save(next, s);
}

// A smaller window pulls the dock back inside it; below the movable width the CSS place is used again.
function onWindowResize(el: HTMLElement, s: DockState, layout: () => void): void {
  if (!el.hasAttribute("data-moved") || el.hasAttribute("data-dragging")) return;
  if (!movable()) {
    clear(el, s);
    layout();
    return;
  }
  const v = viewport();
  apply(el, clampRect(currentRect(el), v.vw, v.vh, v.topMin), s);
  layout();
}

// The saved place, clamped to the window, when the window is wide enough.
function restore(el: HTMLElement, s: DockState, layout: () => void): void {
  const saved = readPlace();
  if (!saved || !movable()) return;
  s.sized = saved.sized;
  const v = viewport();
  apply(el, clampRect(saved, v.vw, v.vh, v.topMin), s);
  layout();
}

// The dock's gestures, keys, reset and restore for the element `ref` holds. `onLayout` is called on every layout change
// (each drag frame, settle end, reset, restore) so the page can refit the space under the table.
export function useDock(ref: RefObject<HTMLElement | null>, onLayout: () => void): UseDock {
  const state = useRef<DockState>({ settleTimer: undefined, lastRect: null, sized: false, stopGesture: null });
  const layoutRef = useRef(onLayout);
  useEffect(() => {
    layoutRef.current = onLayout;
  }, [onLayout]);
  const layout = useCallback(() => layoutRef.current(), []);

  // The saved place is written before the first paint, so a viewer with a saved place never sees the CSS place first.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    restore(el, state.current, layout);
  }, [ref, layout]);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const s = state.current;
    const onResize = () => onWindowResize(el, s, layout);
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      s.stopGesture?.();
      clearTimeout(s.settleTimer);
    };
  }, [ref, layout]);

  return useMemo(() => {
    const reset = () => {
      const el = ref.current;
      if (el) resetPlace(el, state.current, layout);
    };
    return {
      grip: {
        onPointerDown: (event) => {
          const el = ref.current;
          if (el) startGesture(event, el, state.current, layout, moveGesture, false);
        },
        onKeyDown: (event) => {
          const el = ref.current;
          if (el) onKey(event, el, state.current, layout);
        },
        onDoubleClick: reset,
      },
      handle: (name) => ({
        onPointerDown: (event) => {
          const el = ref.current;
          if (el) startGesture(event, el, state.current, layout, resizeGesture(name), true);
        },
      }),
      reset,
    };
  }, [ref, layout]);
}
