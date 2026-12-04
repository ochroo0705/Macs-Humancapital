import { cleanup, fireEvent, render } from "@testing-library/react";
import { useRef } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ResizeHandle } from "./geometry";
import { useDock } from "./useDock";

const KEY = "hr.wsDock.v1";
// Where the CSS puts the dock when it has no inline place.
const CSS_RECT = { left: 200, top: 500, width: 600, height: 200 };
const HANDLES: ResizeHandle[] = ["n", "w", "e", "nw", "ne"];

if (!("PointerEvent" in window)) {
  class PointerEventStub extends MouseEvent {
    readonly pointerId: number;
    constructor(type: string, init: PointerEventInit = {}) {
      super(type, init);
      this.pointerId = init.pointerId ?? 0;
    }
  }
  Object.defineProperty(window, "PointerEvent", { value: PointerEventStub });
}

function Harness({ onLayout }: { onLayout: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const dock = useDock(ref, onLayout);
  return (
    <div ref={ref} data-testid="pane">
      <button
        type="button"
        data-ws-dock-grip=""
        data-testid="grip"
        onPointerDown={dock.grip.onPointerDown}
        onKeyDown={dock.grip.onKeyDown}
        onDoubleClick={dock.grip.onDoubleClick}
      />
      {HANDLES.map((name) => (
        <span
          key={name}
          data-testid={`handle-${name}`}
          data-ws-dock-resize={name}
          onPointerDown={dock.handle(name).onPointerDown}
        />
      ))}
    </div>
  );
}

let headerBottom = 0;
let reducedMotion = false;
const realRect = Element.prototype.getBoundingClientRect;

function num(value: string, fallback: number): number {
  return value === "" ? fallback : parseFloat(value);
}

function rectOf(left: number, top: number, width: number, height: number): DOMRect {
  return { left, top, width, height, right: left + width, bottom: top + height, x: left, y: top, toJSON: () => ({}) } as DOMRect;
}

function setViewport(width: number, height = 800) {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: width });
  Object.defineProperty(window, "innerHeight", { configurable: true, writable: true, value: height });
}

// The pane's rect is its inline place when it has one, else the CSS place; the header is a bar of `headerBottom` height.
beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => setTimeout(() => cb(0), 16));
  vi.stubGlobal("cancelAnimationFrame", (id: number) => clearTimeout(id));
  setViewport(1000);
  reducedMotion = false;
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: (query: string) => ({
      matches: reducedMotion && query.includes("reduce"),
      media: query,
      onchange: null,
      addListener: () => undefined,
      removeListener: () => undefined,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      dispatchEvent: () => false,
    }),
  });
  Element.prototype.setPointerCapture = vi.fn();
  headerBottom = 0;
  Element.prototype.getBoundingClientRect = function (this: Element) {
    if (this.hasAttribute("data-app-header")) return rectOf(0, 0, 1000, headerBottom);
    if (this instanceof HTMLElement && this.dataset.testid === "pane") {
      return rectOf(
        num(this.style.left, CSS_RECT.left),
        num(this.style.top, CSS_RECT.top),
        num(this.style.width, CSS_RECT.width),
        num(this.style.height, CSS_RECT.height),
      );
    }
    return rectOf(0, 0, 0, 0);
  };
});

afterEach(() => {
  cleanup();
  document.querySelectorAll("[data-app-header]").forEach((node) => node.remove());
  localStorage.clear();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  Element.prototype.getBoundingClientRect = realRect;
  vi.restoreAllMocks();
});

function setup(onLayout = vi.fn()) {
  const utils = render(<Harness onLayout={onLayout} />);
  return {
    ...utils,
    onLayout,
    pane: utils.getByTestId("pane"),
    grip: utils.getByTestId("grip"),
    handle: (name: ResizeHandle) => utils.getByTestId(`handle-${name}`),
  };
}

function down(el: HTMLElement, x: number, y: number) {
  fireEvent.pointerDown(el, { button: 0, clientX: x, clientY: y, pointerId: 1 });
}
function move(el: HTMLElement, x: number, y: number) {
  fireEvent.pointerMove(el, { clientX: x, clientY: y, pointerId: 1 });
}
function up(el: HTMLElement, x: number, y: number) {
  fireEvent.pointerUp(el, { clientX: x, clientY: y, pointerId: 1 });
}

describe("useDock", () => {
  it("test_first_drag_writes_the_place_and_sets_data_moved", () => {
    const { grip, pane } = setup();
    down(grip, 500, 600);
    expect(pane.hasAttribute("data-moved")).toBe(true);
    expect(pane.style.left).toBe("200px");
    expect(pane.style.top).toBe("500px");
    expect(pane.style.width).toBe("600px");
    expect(pane.hasAttribute("data-sized")).toBe(false);
  });

  it("test_release_snaps_to_the_near_edge_and_saves_the_place", () => {
    const { grip, pane } = setup();
    down(grip, 500, 600);
    move(grip, 320, 600); // 180 px to the left: the left edge is 20 px, within the snap distance of the 16 px gap
    up(grip, 320, 600);
    expect(pane.style.left).toBe("16px");
    expect(pane.style.top).toBe("500px");
    expect(JSON.parse(localStorage.getItem(KEY) as string)).toEqual({
      left: 16,
      top: 500,
      width: 600,
      height: 200,
      sized: false,
    });
  });

  it("test_move_in_progress_is_only_a_translate", () => {
    const { grip, pane } = setup();
    down(grip, 500, 600);
    move(grip, 450, 630);
    expect(pane.style.translate).toBe("-50px 30px");
    expect(pane.style.left).toBe("200px");
    expect(pane.hasAttribute("data-dragging")).toBe(true);
    expect(pane.hasAttribute("data-settling")).toBe(false);
  });

  it("test_pointercancel_settles_like_release", () => {
    const { grip, pane } = setup();
    down(grip, 500, 600);
    move(grip, 320, 600);
    fireEvent.pointerCancel(grip, { pointerId: 1 });
    expect(pane.hasAttribute("data-dragging")).toBe(false);
    expect(pane.style.left).toBe("16px");
    expect(pane.hasAttribute("data-settling")).toBe(true);
    expect(JSON.parse(localStorage.getItem(KEY) as string).left).toBe(16);
    vi.advanceTimersByTime(260);
    expect(pane.hasAttribute("data-settling")).toBe(false);
  });

  it("test_resize_handle_sets_sized_and_height", () => {
    const { handle, pane } = setup();
    down(handle("n"), 500, 600);
    move(handle("n"), 500, 550); // the top edge goes up by 50 px
    up(handle("n"), 500, 550);
    expect(pane.hasAttribute("data-sized")).toBe(true);
    expect(pane.style.top).toBe("450px");
    expect(pane.style.height).toBe("250px");
    expect(JSON.parse(localStorage.getItem(KEY) as string).sized).toBe(true);
  });

  it("test_arrow_keys_move_and_shift_arrows_resize", () => {
    const { grip, pane } = setup();
    fireEvent.keyDown(grip, { key: "ArrowRight" });
    expect(pane.style.left).toBe("216px");
    expect(pane.hasAttribute("data-moved")).toBe(true);
    expect(pane.hasAttribute("data-settling")).toBe(true);
    vi.advanceTimersByTime(260);
    fireEvent.keyDown(grip, { key: "ArrowDown", altKey: true });
    expect(pane.style.top).toBe("564px");
    vi.advanceTimersByTime(260);
    fireEvent.keyDown(grip, { key: "ArrowDown", shiftKey: true });
    expect(pane.hasAttribute("data-sized")).toBe(true);
    expect(pane.style.top).toBe("596px");
    expect(pane.style.height).toBe("168px");
  });

  it("test_home_and_double_click_reset_and_forget_the_place", () => {
    const { grip, pane } = setup();
    fireEvent.keyDown(grip, { key: "ArrowRight" });
    vi.advanceTimersByTime(260);
    expect(localStorage.getItem(KEY)).not.toBeNull();
    fireEvent.keyDown(grip, { key: "Home" });
    expect(localStorage.getItem(KEY)).toBeNull();
    vi.advanceTimersByTime(260);
    expect(pane.hasAttribute("data-moved")).toBe(false);
    expect(pane.style.left).toBe("");

    fireEvent.keyDown(grip, { key: "ArrowRight" });
    vi.advanceTimersByTime(260);
    fireEvent.doubleClick(grip);
    expect(localStorage.getItem(KEY)).toBeNull();
    vi.advanceTimersByTime(260);
    expect(pane.hasAttribute("data-moved")).toBe(false);
    expect(pane.style.left).toBe("");
  });

  it("test_saved_place_is_restored_and_clamped_on_mount", () => {
    localStorage.setItem(KEY, JSON.stringify({ left: 2000, top: 300, width: 400, height: 200, sized: true }));
    const { pane, onLayout } = setup();
    expect(pane.hasAttribute("data-moved")).toBe(true);
    expect(pane.hasAttribute("data-sized")).toBe(true);
    expect(pane.style.left).toBe("592px"); // 1000 - 400 - 8
    expect(pane.style.top).toBe("300px");
    expect(pane.style.height).toBe("200px");
    expect(onLayout).toHaveBeenCalled();
  });

  it("test_corrupt_saved_place_leaves_the_css_place", () => {
    localStorage.setItem(KEY, "{not json");
    const { pane } = setup();
    expect(pane.hasAttribute("data-moved")).toBe(false);
    expect(pane.style.left).toBe("");
    localStorage.setItem(KEY, '{"left":1}');
    cleanup();
    const again = setup();
    expect(again.pane.hasAttribute("data-moved")).toBe(false);
  });

  it("test_window_resize_clamps_a_moved_dock", () => {
    localStorage.setItem(KEY, JSON.stringify({ left: 380, top: 300, width: 600, height: 200, sized: false }));
    const { pane, onLayout } = setup();
    expect(pane.style.left).toBe("380px");
    setViewport(800);
    window.dispatchEvent(new Event("resize"));
    expect(pane.style.left).toBe("192px"); // 800 - 600 - 8
    expect(onLayout).toHaveBeenCalled();
  });

  it("test_under_640_px_nothing_moves_and_the_inline_place_is_dropped", () => {
    setViewport(600);
    const first = setup();
    down(first.grip, 500, 600);
    fireEvent.keyDown(first.grip, { key: "ArrowRight" });
    expect(first.pane.hasAttribute("data-moved")).toBe(false);
    cleanup();

    setViewport(1000);
    const second = setup();
    fireEvent.keyDown(second.grip, { key: "ArrowRight" });
    expect(second.pane.hasAttribute("data-moved")).toBe(true);
    setViewport(600);
    window.dispatchEvent(new Event("resize"));
    expect(second.pane.hasAttribute("data-moved")).toBe(false);
    expect(second.pane.style.left).toBe("");
  });

  it("test_top_inset_is_the_header_bottom", () => {
    const header = document.createElement("header");
    header.setAttribute("data-app-header", "");
    document.body.appendChild(header);
    headerBottom = 60;
    const { grip, pane } = setup();
    down(grip, 500, 600);
    move(grip, 500, 100); // dragged far up: the dock stops at the header bottom + MARGIN (68)
    expect(pane.style.translate).toBe("0px -432px");
    up(grip, 500, 100);
    expect(pane.style.top).toBe("68px");
  });

  it("test_reduced_motion_never_sets_data_settling", () => {
    reducedMotion = true;
    const { grip, pane, onLayout } = setup();
    fireEvent.keyDown(grip, { key: "ArrowRight" });
    expect(pane.hasAttribute("data-settling")).toBe(false);
    expect(pane.style.left).toBe("216px");
    down(grip, 500, 600);
    move(grip, 320, 600);
    up(grip, 320, 600);
    expect(pane.hasAttribute("data-settling")).toBe(false);
    expect(pane.style.left).toBe("16px");
    expect(onLayout).toHaveBeenCalled();
  });

  it("test_unmount_removes_listeners_and_timers", () => {
    const { grip, unmount, onLayout } = setup();
    fireEvent.keyDown(grip, { key: "ArrowRight" }); // a settle timer is pending
    down(grip, 500, 600);
    move(grip, 450, 600); // a gesture is open with a frame pending
    const removeGrip = vi.spyOn(grip, "removeEventListener");
    const removeWindow = vi.spyOn(window, "removeEventListener");
    unmount();
    const gripEvents = removeGrip.mock.calls.map((call) => call[0]);
    expect(gripEvents).toEqual(expect.arrayContaining(["pointermove", "pointerup", "pointercancel"]));
    expect(removeWindow.mock.calls.map((call) => call[0])).toContain("resize");
    // No timer or frame of the dock survives: running everything still pending calls no layout callback.
    const layoutCalls = onLayout.mock.calls.length;
    vi.runAllTimers();
    expect(onLayout.mock.calls.length).toBe(layoutCalls);
  });

  it("test_on_layout_is_called_during_a_drag_and_after_settle", () => {
    const { grip, onLayout } = setup();
    down(grip, 500, 600);
    move(grip, 450, 600);
    vi.advanceTimersByTime(16);
    expect(onLayout).toHaveBeenCalled();
    up(grip, 450, 600);
    const before = onLayout.mock.calls.length;
    vi.advanceTimersByTime(260);
    expect(onLayout.mock.calls.length).toBeGreaterThan(before);
  });

  it("test_a_resize_started_while_a_reset_settles_keeps_its_place", () => {
    const { grip, handle, pane } = setup();
    fireEvent.keyDown(grip, { key: "ArrowRight" }); // the place moves to left 216
    vi.advanceTimersByTime(260);
    fireEvent.keyDown(grip, { key: "Home" }); // the reset starts: its end is due 260 ms later
    vi.advanceTimersByTime(100);
    down(handle("n"), 500, 600); // a resize begins inside that window and is still held when it would end
    move(handle("n"), 500, 550);
    vi.advanceTimersByTime(300); // well past the reset's 260 ms: its end must not wipe the gesture
    expect(pane.hasAttribute("data-moved")).toBe(true);
    expect(pane.hasAttribute("data-sized")).toBe(true);
    expect(pane.style.top).toBe("450px");
    expect(pane.style.height).toBe("250px");
    up(handle("n"), 500, 550);
    expect(pane.style.height).toBe("250px");
  });

  it("test_lost_pointer_capture_ends_a_gesture_like_release", () => {
    const { grip, pane } = setup();
    down(grip, 500, 600);
    move(grip, 320, 600);
    fireEvent(grip, new Event("lostpointercapture"));
    expect(pane.hasAttribute("data-dragging")).toBe(false);
    expect(pane.style.left).toBe("16px");
    expect(JSON.parse(localStorage.getItem(KEY) as string).left).toBe(16);
  });
});
