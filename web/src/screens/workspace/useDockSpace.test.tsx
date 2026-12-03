import { act, cleanup, renderHook } from "@testing-library/react";
import type { RefObject } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useDockSpace } from "./useDockSpace";

// jsdom has no layout: the dock's rect is a stub that the test moves, and the window height is fixed at 800.
const WINDOW_HEIGHT = 800;

type Observer = { callback: ResizeObserverCallback; observe: ReturnType<typeof vi.fn>; disconnect: ReturnType<typeof vi.fn> };
const observers: Observer[] = [];

class FakeResizeObserver {
  observe: ReturnType<typeof vi.fn>;
  disconnect: ReturnType<typeof vi.fn>;
  callback: ResizeObserverCallback;
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback;
    this.observe = vi.fn();
    this.disconnect = vi.fn();
    observers.push(this);
  }
  unobserve() {}
}

function setup(top: number, bottom: number) {
  const box = { top, bottom };
  const dock = document.createElement("aside");
  dock.getBoundingClientRect = () =>
    ({
      top: box.top,
      bottom: box.bottom,
      left: 0,
      right: 0,
      width: 0,
      height: box.bottom - box.top,
      x: 0,
      y: box.top,
      toJSON() {},
    }) as DOMRect;
  const frame = document.createElement("div");
  const dockRef: RefObject<HTMLElement | null> = { current: dock };
  const frameRef: RefObject<HTMLElement | null> = { current: frame };
  return { box, dock, frame, dockRef, frameRef };
}

beforeEach(() => {
  Object.defineProperty(window, "innerHeight", { configurable: true, value: WINDOW_HEIGHT });
  observers.length = 0;
  vi.stubGlobal("ResizeObserver", FakeResizeObserver);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("useDockSpace", () => {
  it("test_dock_at_the_bottom_pads_the_frame_by_its_height_plus_16", () => {
    // The dock runs from 600 to 780, 48 px above the bottom of an 800 px window: it sits at the bottom.
    const { frame, dockRef, frameRef } = setup(600, 780);
    renderHook(() => useDockSpace(dockRef, frameRef));
    // ceil(800 - 600 + 16) = 216
    expect(frame.style.paddingBottom).toBe("216px");
  });

  it("test_dock_moved_up_pads_nothing", () => {
    // The dock's bottom is at 500, far above the window bottom: it floats over the table and needs no space.
    const { frame, dockRef, frameRef } = setup(300, 500);
    renderHook(() => useDockSpace(dockRef, frameRef));
    expect(frame.style.paddingBottom).toBe("0px");
  });

  it("test_refit_runs_on_resize_and_on_the_observer", () => {
    const { box, frame, dockRef, frameRef } = setup(600, 780);
    const { result } = renderHook(() => useDockSpace(dockRef, frameRef));
    expect(frame.style.paddingBottom).toBe("216px");

    // The dock is moved up: a window resize refits the frame.
    box.top = 300;
    box.bottom = 500;
    act(() => {
      window.dispatchEvent(new Event("resize"));
    });
    expect(frame.style.paddingBottom).toBe("0px");

    // The dock is back at the bottom: the ResizeObserver of the dock refits the frame.
    box.top = 600;
    box.bottom = 780;
    const observer = observers[0];
    expect(observer.observe).toHaveBeenCalledWith(dockRef.current);
    act(() => observer.callback([], observer as unknown as ResizeObserver));
    expect(frame.style.paddingBottom).toBe("216px");

    // refit() (the dock's onLayout) does the same on demand.
    box.top = 300;
    box.bottom = 500;
    act(() => result.current.refit());
    expect(frame.style.paddingBottom).toBe("0px");
  });

  it("test_observer_is_disconnected_on_unmount", () => {
    const { dockRef, frameRef } = setup(600, 780);
    const add = vi.spyOn(window, "addEventListener");
    const remove = vi.spyOn(window, "removeEventListener");
    const { unmount } = renderHook(() => useDockSpace(dockRef, frameRef));
    expect(observers).toHaveLength(1);
    const onResize = add.mock.calls.find(([type]) => type === "resize")?.[1];
    expect(onResize).toBeDefined();
    unmount();
    expect(observers[0].disconnect).toHaveBeenCalled();
    expect(remove).toHaveBeenCalledWith("resize", onResize);
    add.mockRestore();
    remove.mockRestore();
  });

  it("test_falls_back_to_the_second_element_when_no_frame", () => {
    // No table frame is mounted (the chart view): the fallback element the page gives takes the space instead.
    const { dockRef } = setup(600, 780);
    const slot = document.createElement("section");
    const frameRef: RefObject<HTMLElement | null> = { current: null };
    const fallbackRef: RefObject<HTMLElement | null> = { current: slot };
    renderHook(() => useDockSpace(dockRef, frameRef, fallbackRef));
    // ceil(800 - 600 + 16) = 216
    expect(slot.style.paddingBottom).toBe("216px");
  });

  it("test_the_space_moves_back_to_the_frame_when_it_is_mounted", () => {
    // The fallback still holds space from the chart view; once the frame is mounted only the frame holds it.
    const { frame, dockRef, frameRef } = setup(600, 780);
    const slot = document.createElement("section");
    slot.style.paddingBottom = "216px";
    const fallbackRef: RefObject<HTMLElement | null> = { current: slot };
    renderHook(() => useDockSpace(dockRef, frameRef, fallbackRef));
    expect(frame.style.paddingBottom).toBe("216px");
    expect(slot.style.paddingBottom).toBe("");
  });
});
