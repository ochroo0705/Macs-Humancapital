import { afterEach, describe, expect, it, vi } from "vitest";
import { forgetPlace, readPlace, writePlace } from "./place";

const KEY = "hr.wsDock.v1";
const PLACE = { left: 16, top: 300, width: 400, height: 200, sized: true };

afterEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("saved dock place", () => {
  it("test_roundtrip_in_the_django_shape", () => {
    writePlace(PLACE);
    const raw = localStorage.getItem(KEY);
    expect(raw).not.toBeNull();
    expect(Object.keys(JSON.parse(raw as string))).toEqual(["left", "top", "width", "height", "sized"]);
    expect(raw).toBe('{"left":16,"top":300,"width":400,"height":200,"sized":true}');
    expect(readPlace()).toEqual(PLACE);
  });

  it("reads no place when nothing is stored and treats sized as true only for exactly true", () => {
    expect(readPlace()).toBeNull();
    localStorage.setItem(KEY, '{"left":1,"top":2,"width":3,"height":4}');
    expect(readPlace()).toEqual({ left: 1, top: 2, width: 3, height: 4, sized: false });
    localStorage.setItem(KEY, '{"left":1,"top":2,"width":3,"height":4,"sized":"true"}');
    expect(readPlace()?.sized).toBe(false);
  });

  it("test_broken_json_is_none", () => {
    localStorage.setItem(KEY, "{not json");
    expect(readPlace()).toBeNull();
    localStorage.setItem(KEY, "null");
    expect(readPlace()).toBeNull();
    localStorage.setItem(KEY, '"text"');
    expect(readPlace()).toBeNull();
  });

  it("test_missing_or_infinite_field_is_none", () => {
    localStorage.setItem(KEY, '{"left":1,"top":2,"width":3,"sized":true}');
    expect(readPlace()).toBeNull();
    localStorage.setItem(KEY, '{"left":1,"top":2,"width":"3","height":4,"sized":true}');
    expect(readPlace()).toBeNull();
    localStorage.setItem(KEY, '{"left":null,"top":2,"width":3,"height":4,"sized":true}');
    expect(readPlace()).toBeNull();
    localStorage.setItem(KEY, '{"left":1e999,"top":2,"width":3,"height":4,"sized":true}');
    expect(readPlace()).toBeNull();
  });

  it("test_a_throwing_storage_is_swallowed_on_read_write_and_forget", () => {
    const boom = () => {
      throw new Error("storage blocked");
    };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(boom);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(boom);
    vi.spyOn(Storage.prototype, "removeItem").mockImplementation(boom);
    expect(() => readPlace()).not.toThrow();
    expect(readPlace()).toBeNull();
    expect(() => writePlace(PLACE)).not.toThrow();
    expect(() => forgetPlace()).not.toThrow();
  });

  it("forgetPlace removes the stored place", () => {
    writePlace(PLACE);
    forgetPlace();
    expect(localStorage.getItem(KEY)).toBeNull();
    expect(readPlace()).toBeNull();
  });

  it("test_a_value_written_by_dock_js_is_read", () => {
    // The text dock.js writes with JSON.stringify for a dock that was resized.
    localStorage.setItem(KEY, '{"left":16,"top":300,"width":400,"height":200,"sized":false}');
    expect(readPlace()).toEqual({ left: 16, top: 300, width: 400, height: 200, sized: false });
  });
});
