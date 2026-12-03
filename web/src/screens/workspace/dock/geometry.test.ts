import { describe, expect, it } from "vitest";
import { clampRect, keyRect, resizeRect, snapRect } from "./geometry";

const VW = 1280;
const VH = 800;
const TOP = 8;

describe("dock geometry", () => {
  it("clampRect keeps the dock inside the screen and not smaller than the minimum", () => {
    const out = clampRect({ left: -50, top: 900, width: 100, height: 50 }, VW, VH, TOP);
    expect(out.left).toBe(8);
    expect(out.width).toBe(320);
    expect(out.height).toBe(140);
    expect(out.top).toBe(VH - 140 - 8);
  });

  it("clampRect never lets the dock grow past the screen less the margins", () => {
    const out = clampRect({ left: 0, top: 0, width: 5000, height: 5000 }, VW, VH, TOP);
    expect(out.width).toBe(VW - 16);
    expect(out.height).toBe(VH - 16);
    expect(out.left).toBe(8);
    expect(out.top).toBe(8);
  });

  it("clampRect on a window narrower than the minimum width fits the window", () => {
    const out = clampRect({ left: 0, top: 0, width: 400, height: 300 }, 300, VH, TOP);
    expect(out.width).toBe(284);
  });

  it("snapRect snaps to the near edge and to the centre line, and leaves a far place alone", () => {
    const edge = snapRect({ left: 30, top: 300, width: 400, height: 200 }, VW, VH, TOP);
    expect(edge.left).toBe(16);
    expect(edge.top).toBe(300);
    const bottom = snapRect({ left: 400, top: VH - 200 - 30, width: 400, height: 200 }, VW, VH, TOP);
    expect(bottom.top).toBe(VH - 200 - 16);
    const centre = snapRect({ left: (VW - 400) / 2 + 10, top: 300, width: 400, height: 200 }, VW, VH, TOP);
    expect(centre.left).toBe((VW - 400) / 2);
    const far = snapRect({ left: 200, top: 300, width: 400, height: 200 }, VW, VH, TOP);
    expect(far).toEqual({ left: 200, top: 300, width: 400, height: 200 });
  });

  it("resizeRect from the top edge moves the top and keeps the bottom", () => {
    const start = { left: 100, top: 400, width: 600, height: 300 };
    const out = resizeRect(start, "n", 0, -100, VW, VH, TOP);
    expect(out.top).toBe(300);
    expect(out.height).toBe(400);
    expect(out.left).toBe(100);
    expect(out.width).toBe(600);
  });

  it("resizeRect from the left edge keeps the right edge, and stops at the minimum width", () => {
    const start = { left: 100, top: 400, width: 600, height: 300 };
    const wider = resizeRect(start, "w", -50, 0, VW, VH, TOP);
    expect(wider.left).toBe(50);
    expect(wider.width).toBe(650);
    const tight = resizeRect(start, "w", 500, 0, VW, VH, TOP);
    expect(tight.width).toBe(320);
    expect(tight.left + tight.width).toBe(700);
  });

  it("resizeRect from the right edge stops at the screen and at the minimum width", () => {
    const start = { left: 100, top: 400, width: 600, height: 300 };
    expect(resizeRect(start, "e", 5000, 0, VW, VH, TOP).width).toBe(VW - 8 - 100);
    expect(resizeRect(start, "e", -5000, 0, VW, VH, TOP).width).toBe(320);
  });

  it("resizeRect from a corner changes both edges it holds", () => {
    const start = { left: 100, top: 400, width: 600, height: 300 };
    const out = resizeRect(start, "ne", 40, -60, VW, VH, TOP);
    expect(out.width).toBe(640);
    expect(out.height).toBe(360);
    expect(out.top).toBe(340);
  });

  it("keyRect moves by a step, by a bigger step with Alt, and resizes with Shift", () => {
    const rect = { left: 100, top: 400, width: 600, height: 300 };
    expect(keyRect(rect, "ArrowLeft", false, false, VW, VH, TOP)?.left).toBe(84);
    expect(keyRect(rect, "ArrowDown", false, true, VW, VH, TOP)?.top).toBe(464);
    const grown = keyRect(rect, "ArrowUp", true, false, VW, VH, TOP);
    expect(grown?.height).toBe(332);
    expect(grown?.top).toBe(368);
    expect(keyRect(rect, "ArrowRight", true, false, VW, VH, TOP)?.width).toBe(632);
    expect(keyRect(rect, "a", false, false, VW, VH, TOP)).toBeNull();
  });

  it("keyRect is clamped to the screen", () => {
    const rect = { left: 8, top: 8, width: 600, height: 300 };
    expect(keyRect(rect, "ArrowLeft", false, false, VW, VH, TOP)?.left).toBe(8);
    expect(keyRect(rect, "ArrowUp", false, false, VW, VH, TOP)?.top).toBe(8);
  });

  it("the dock stays below the top bar: move, resize and keys all stop at the bar", () => {
    const bar = 66; // the top bar's bottom (58) plus the margin (8)
    expect(clampRect({ left: 100, top: -200, width: 600, height: 300 }, VW, VH, bar).top).toBe(66);
    expect(clampRect({ left: 100, top: 100, width: 600, height: 5000 }, VW, VH, bar).height).toBe(VH - 66 - 8);
    const start = { left: 100, top: 300, width: 600, height: 400 };
    expect(resizeRect(start, "n", 0, -900, VW, VH, bar).top).toBe(66);
    expect(keyRect({ left: 100, top: 70, width: 600, height: 300 }, "ArrowUp", false, true, VW, VH, bar)?.top).toBe(66);
  });

  it("test_top_inset_keeps_the_dock_below_the_bar", () => {
    const top = 64;
    expect(clampRect({ left: 100, top: -200, width: 600, height: 300 }, VW, VH, top).top).toBe(64);
    expect(snapRect({ left: 100, top: 70, width: 600, height: 300 }, VW, VH, top).top).toBe(64);
    expect(clampRect(snapRect({ left: 100, top: -30, width: 600, height: 300 }, VW, VH, top), VW, VH, top).top).toBe(64);
    const start = { left: 100, top: 300, width: 600, height: 400 };
    expect(resizeRect(start, "n", 0, -900, VW, VH, top).top).toBe(64);
    expect(keyRect({ left: 100, top: 70, width: 600, height: 300 }, "ArrowUp", false, false, VW, VH, top)?.top).toBe(64);
  });

  it("test_resize_handles_keep_the_opposite_edges", () => {
    const start = { left: 100, top: 400, width: 600, height: 300 };
    const right = start.left + start.width; // 700
    const bottom = start.top + start.height; // 700

    const w = resizeRect(start, "w", -50, 0, VW, VH, TOP);
    expect(w.left + w.width).toBe(right);
    expect(w.top).toBe(start.top);
    expect(w.height).toBe(start.height);

    const e = resizeRect(start, "e", 50, 0, VW, VH, TOP);
    expect(e.left).toBe(start.left);
    expect(e.top).toBe(start.top);
    expect(e.height).toBe(start.height);

    const n = resizeRect(start, "n", 0, -100, VW, VH, TOP);
    expect(n.top + n.height).toBe(bottom);
    expect(n.left).toBe(start.left);
    expect(n.width).toBe(start.width);

    const nw = resizeRect(start, "nw", -40, -40, VW, VH, TOP);
    expect(nw.left + nw.width).toBe(right);
    expect(nw.top + nw.height).toBe(bottom);

    const ne = resizeRect(start, "ne", 40, -60, VW, VH, TOP);
    expect(ne.left).toBe(start.left);
    expect(ne.top + ne.height).toBe(bottom);
  });

  it("test_key_rect_returns_null_for_other_keys", () => {
    const rect = { left: 100, top: 400, width: 600, height: 300 };
    expect(keyRect(rect, "Enter", false, false, VW, VH, TOP)).toBeNull();
    expect(keyRect(rect, "Enter", true, false, VW, VH, TOP)).toBeNull();
    expect(keyRect(rect, "a", true, true, VW, VH, TOP)).toBeNull();
    expect(keyRect(rect, "Escape", false, true, VW, VH, TOP)).toBeNull();
  });

  it("test_key_rect_shift_resizes_and_alt_moves_far", () => {
    const rect = { left: 100, top: 400, width: 600, height: 300 };
    // Alt moves by 64, not 16.
    expect(keyRect(rect, "ArrowRight", false, true, VW, VH, TOP)?.left).toBe(164);
    // Shift resizes by 32 whether or not Alt is held: the resize step is fixed.
    expect(keyRect(rect, "ArrowLeft", true, true, VW, VH, TOP)?.width).toBe(568);
    expect(keyRect(rect, "ArrowLeft", true, false, VW, VH, TOP)?.width).toBe(568);
    // Shift+ArrowDown shrinks from the top edge: top moves down, height shrinks.
    const shorter = keyRect(rect, "ArrowDown", true, false, VW, VH, TOP);
    expect(shorter?.top).toBe(432);
    expect(shorter?.height).toBe(268);
  });
});
