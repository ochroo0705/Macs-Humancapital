// The chat dock's pure geometry (no DOM): the rect it sits in, kept on screen, snapped on release, resized from a handle
// or moved by the arrow keys. Ported from app/static/js/dock.js; the same constants and the same cases (dock.test.mjs).
// The module-level topMin of dock.js is a parameter here: the dock never goes higher than topMin (the bottom of the top
// bar plus MARGIN, measured by the caller).

export type Rect = { left: number; top: number; width: number; height: number };
export type ResizeHandle = "n" | "w" | "e" | "nw" | "ne";

export const MARGIN = 8; // the dock never touches the screen edge closer than this
export const SNAP_MARGIN = 16; // the gap it sits at when it snaps to an edge
export const SNAP_DISTANCE = 24; // a release this close to an edge (or the centre line) snaps to it
export const MIN_WIDTH = 320;
export const MIN_HEIGHT = 140;
export const KEY_STEP = 16;
export const KEY_STEP_BIG = 64;
export const RESIZE_STEP = 32;
export const MIN_VIEWPORT = 640; // below this width the dock is not movable

function limit(value: number, low: number, high: number): number {
  return Math.max(low, Math.min(high, value));
}

// A rect kept inside the viewport: not smaller than the minimum, not bigger than the screen less the margin, fully
// visible, and never above topMin.
export function clampRect(rect: Rect, vw: number, vh: number, topMin: number): Rect {
  const width = limit(rect.width, Math.min(MIN_WIDTH, vw - 2 * MARGIN), vw - 2 * MARGIN);
  const height = limit(rect.height, Math.min(MIN_HEIGHT, vh - topMin - MARGIN), vh - topMin - MARGIN);
  return {
    left: limit(rect.left, MARGIN, Math.max(MARGIN, vw - width - MARGIN)),
    top: limit(rect.top, topMin, Math.max(topMin, vh - height - MARGIN)),
    width,
    height,
  };
}

// On release the dock snaps to the left, right, top or bottom gap, and to the horizontal centre, when it is within
// SNAP_DISTANCE of it. The size is not changed.
export function snapRect(rect: Rect, vw: number, vh: number, topMin: number): Rect {
  let left = rect.left;
  let top = rect.top;
  const right = vw - rect.left - rect.width;
  const bottom = vh - rect.top - rect.height;
  if (Math.abs(left - SNAP_MARGIN) <= SNAP_DISTANCE) left = SNAP_MARGIN;
  else if (Math.abs(right - SNAP_MARGIN) <= SNAP_DISTANCE) left = vw - rect.width - SNAP_MARGIN;
  else if (Math.abs(rect.left + rect.width / 2 - vw / 2) <= SNAP_DISTANCE) left = (vw - rect.width) / 2;
  if (Math.abs(top - topMin) <= SNAP_DISTANCE) top = topMin;
  else if (Math.abs(bottom - SNAP_MARGIN) <= SNAP_DISTANCE) top = vh - rect.height - SNAP_MARGIN;
  return { left, top, width: rect.width, height: rect.height };
}

// The rect after dragging a handle by (dx, dy) from the start rect. The handle names the edges it holds: n, w, e, nw,
// ne. The opposite edges stay where they are; the result is clamped to the minimum, to the screen and to topMin.
export function resizeRect(
  start: Rect,
  handle: ResizeHandle,
  dx: number,
  dy: number,
  vw: number,
  vh: number,
  topMin: number,
): Rect {
  let left = start.left;
  let top = start.top;
  let right = start.left + start.width;
  const bottom = start.top + start.height;
  if (handle.indexOf("w") >= 0) left = limit(start.left + dx, MARGIN, right - Math.min(MIN_WIDTH, right - MARGIN));
  if (handle.indexOf("e") >= 0) right = limit(right + dx, left + Math.min(MIN_WIDTH, vw - MARGIN - left), vw - MARGIN);
  if (handle.indexOf("n") >= 0) top = limit(start.top + dy, topMin, bottom - Math.min(MIN_HEIGHT, bottom - topMin));
  return { left, top, width: right - left, height: bottom - top };
}

// Arrow keys on the grip: the rect moved by a step (plain) or resized by a step (Shift), then clamped. Alt makes a move
// bigger. Any other key gives null.
export function keyRect(
  rect: Rect,
  key: string,
  resize: boolean,
  big: boolean,
  vw: number,
  vh: number,
  topMin: number,
): Rect | null {
  const step = resize ? RESIZE_STEP : big ? KEY_STEP_BIG : KEY_STEP;
  const next: Rect = { left: rect.left, top: rect.top, width: rect.width, height: rect.height };
  if (resize) {
    if (key === "ArrowLeft") next.width -= step;
    else if (key === "ArrowRight") next.width += step;
    else if (key === "ArrowUp") {
      next.top -= step;
      next.height += step;
    } else if (key === "ArrowDown") {
      next.top += step;
      next.height -= step;
    } else return null;
  } else if (key === "ArrowLeft") next.left -= step;
  else if (key === "ArrowRight") next.left += step;
  else if (key === "ArrowUp") next.top -= step;
  else if (key === "ArrowDown") next.top += step;
  else return null;
  return clampRect(next, vw, vh, topMin);
}
