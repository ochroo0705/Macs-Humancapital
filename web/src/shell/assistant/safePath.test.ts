// isRelativePath: the port of isRelativePath in app/static/js/thread_store.js. A path is used for a link only when it is a
// same-site path: one "/" first (not "//" or "/\", which a browser reads as another host), no spaces or control
// characters, and at most 2000 characters.
import { describe, expect, it } from "vitest";
import { isRelativePath } from "./safePath";

describe("isRelativePath", () => {
  it("accepts a same-site path, with a query and a hash", () => {
    expect(isRelativePath("/")).toBe(true);
    expect(isRelativePath("/assistant/pick/")).toBe(true);
    expect(isRelativePath("/reports/staff-list/?x=1")).toBe(true);
    expect(isRelativePath("/ok?a=1#b")).toBe(true);
    expect(isRelativePath("/ажилтан/1/")).toBe(true);
  });

  it("rejects a path that starts with // or /\\ (another host to a browser)", () => {
    expect(isRelativePath("//evil.example/x")).toBe(false);
    expect(isRelativePath("/\\evil")).toBe(false);
    expect(isRelativePath("/\\evil.example/x")).toBe(false);
  });

  it("rejects a scheme and an absolute URL", () => {
    expect(isRelativePath("javascript:alert(1)")).toBe(false);
    expect(isRelativePath("https://x")).toBe(false);
    expect(isRelativePath("https://evil.example/")).toBe(false);
  });

  it("rejects a path with no leading slash", () => {
    expect(isRelativePath("assistant/pick/")).toBe(false);
  });

  it("rejects a space, a tab, a newline and another control character", () => {
    expect(isRelativePath("/a b")).toBe(false);
    expect(isRelativePath("/a\tb")).toBe(false);
    expect(isRelativePath("/a\nb")).toBe(false);
    expect(isRelativePath("/a\x7fb")).toBe(false);
  });

  it("rejects the empty string", () => {
    expect(isRelativePath("")).toBe(false);
  });

  it("accepts a path of 2000 characters and rejects one of 2001", () => {
    expect(isRelativePath("/" + "a".repeat(1999))).toBe(true);
    expect(isRelativePath("/" + "a".repeat(2000))).toBe(false);
  });
});
