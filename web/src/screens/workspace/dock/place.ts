import type { Rect } from "./geometry";

// The chat dock's saved place, in the same localStorage key and the same JSON shape as app/static/js/dock.js writes, so a
// place saved in Django works in React and back. Storage can be blocked or full (a private window): every call swallows
// the error, and the place is then just not remembered.

export type Place = Rect & { sized: boolean };

const STORE_KEY = "hr.wsDock.v1";

// The stored place, or null: no value, broken JSON, a missing field or a non-finite number. sized is true only when the
// stored value is exactly true.
export function readPlace(): Place | null {
  try {
    const data: unknown = JSON.parse(window.localStorage.getItem(STORE_KEY) || "null");
    if (data && typeof data === "object") {
      const record = data as Record<string, unknown>;
      const fields = ["left", "top", "width", "height"] as const;
      if (fields.every((k) => typeof record[k] === "number" && Number.isFinite(record[k]))) {
        return {
          left: record.left as number,
          top: record.top as number,
          width: record.width as number,
          height: record.height as number,
          sized: record.sized === true,
        };
      }
    }
  } catch {
    /* a broken value, or no storage: the same as none */
  }
  return null;
}

export function writePlace(place: Place): void {
  try {
    window.localStorage.setItem(
      STORE_KEY,
      JSON.stringify({
        left: place.left,
        top: place.top,
        width: place.width,
        height: place.height,
        sized: place.sized,
      }),
    );
  } catch {
    /* no storage: the place is just not remembered */
  }
}

export function forgetPlace(): void {
  try {
    window.localStorage.removeItem(STORE_KEY);
  } catch {
    /* nothing to forget */
  }
}
