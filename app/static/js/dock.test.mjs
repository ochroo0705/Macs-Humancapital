// Unit tests for dock.js: the pure helpers only. Run: node --test <this file>.
import { createRequire } from "node:module";
import { test } from "node:test";
import assert from "node:assert/strict";

const require = createRequire(import.meta.url);
const { clampRect, snapRect, resizeRect, keyRect, setTopInset } = require("./dock.js");

const VW = 1280;
const VH = 800;

test("clampRect keeps the dock inside the screen and not smaller than the minimum", () => {
  const out = clampRect({ left: -50, top: 900, width: 100, height: 50 }, VW, VH);
  assert.equal(out.left, 8);
  assert.equal(out.width, 320);
  assert.equal(out.height, 140);
  assert.equal(out.top, VH - 140 - 8);
});

test("clampRect never lets the dock grow past the screen less the margins", () => {
  const out = clampRect({ left: 0, top: 0, width: 5000, height: 5000 }, VW, VH);
  assert.equal(out.width, VW - 16);
  assert.equal(out.height, VH - 16);
  assert.equal(out.left, 8);
  assert.equal(out.top, 8);
});

test("clampRect on a window narrower than the minimum width fits the window", () => {
  const out = clampRect({ left: 0, top: 0, width: 400, height: 300 }, 300, VH);
  assert.equal(out.width, 284);
});

test("snapRect snaps to the near edge and to the centre line, and leaves a far place alone", () => {
  const edge = snapRect({ left: 30, top: 300, width: 400, height: 200 }, VW, VH);
  assert.equal(edge.left, 16);
  assert.equal(edge.top, 300);
  const bottom = snapRect({ left: 400, top: VH - 200 - 30, width: 400, height: 200 }, VW, VH);
  assert.equal(bottom.top, VH - 200 - 16);
  const centre = snapRect({ left: (VW - 400) / 2 + 10, top: 300, width: 400, height: 200 }, VW, VH);
  assert.equal(centre.left, (VW - 400) / 2);
  const far = snapRect({ left: 200, top: 300, width: 400, height: 200 }, VW, VH);
  assert.deepEqual(far, { left: 200, top: 300, width: 400, height: 200 });
});

test("resizeRect from the top edge moves the top and keeps the bottom", () => {
  const start = { left: 100, top: 400, width: 600, height: 300 };
  const out = resizeRect(start, "n", 0, -100, VW, VH);
  assert.equal(out.top, 300);
  assert.equal(out.height, 400);
  assert.equal(out.left, 100);
  assert.equal(out.width, 600);
});

test("resizeRect from the left edge keeps the right edge, and stops at the minimum width", () => {
  const start = { left: 100, top: 400, width: 600, height: 300 };
  const wider = resizeRect(start, "w", -50, 0, VW, VH);
  assert.equal(wider.left, 50);
  assert.equal(wider.width, 650);
  const tight = resizeRect(start, "w", 500, 0, VW, VH);
  assert.equal(tight.width, 320);
  assert.equal(tight.left + tight.width, 700);
});

test("resizeRect from the right edge stops at the screen and at the minimum width", () => {
  const start = { left: 100, top: 400, width: 600, height: 300 };
  assert.equal(resizeRect(start, "e", 5000, 0, VW, VH).width, VW - 8 - 100);
  assert.equal(resizeRect(start, "e", -5000, 0, VW, VH).width, 320);
});

test("resizeRect from a corner changes both edges it holds", () => {
  const start = { left: 100, top: 400, width: 600, height: 300 };
  const out = resizeRect(start, "ne", 40, -60, VW, VH);
  assert.equal(out.width, 640);
  assert.equal(out.height, 360);
  assert.equal(out.top, 340);
});

test("keyRect moves by a step, by a bigger step with Alt, and resizes with Shift", () => {
  const rect = { left: 100, top: 400, width: 600, height: 300 };
  assert.equal(keyRect(rect, "ArrowLeft", false, false, VW, VH).left, 84);
  assert.equal(keyRect(rect, "ArrowDown", false, true, VW, VH).top, 464);
  const grown = keyRect(rect, "ArrowUp", true, false, VW, VH);
  assert.equal(grown.height, 332);
  assert.equal(grown.top, 368);
  assert.equal(keyRect(rect, "ArrowRight", true, false, VW, VH).width, 632);
  assert.equal(keyRect(rect, "a", false, false, VW, VH), null);
});

test("keyRect is clamped to the screen", () => {
  const rect = { left: 8, top: 8, width: 600, height: 300 };
  assert.equal(keyRect(rect, "ArrowLeft", false, false, VW, VH).left, 8);
  assert.equal(keyRect(rect, "ArrowUp", false, false, VW, VH).top, 8);
});

test("the dock stays below the top bar: move, resize and keys all stop at the bar", () => {
  setTopInset(58);
  try {
    assert.equal(clampRect({ left: 100, top: -200, width: 600, height: 300 }, VW, VH).top, 66);
    assert.equal(clampRect({ left: 100, top: 100, width: 600, height: 5000 }, VW, VH).height, VH - 66 - 8);
    const start = { left: 100, top: 300, width: 600, height: 400 };
    assert.equal(resizeRect(start, "n", 0, -900, VW, VH).top, 66);
    assert.equal(keyRect({ left: 100, top: 70, width: 600, height: 300 }, "ArrowUp", false, true, VW, VH).top, 66);
  } finally {
    setTopInset(0);
  }
});
