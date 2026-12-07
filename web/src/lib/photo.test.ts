import { describe, expect, it } from "vitest";
import { photoSrc, photoSrcSet } from "./photo";

describe("photo URLs", () => {
  it("uses an API path as it comes, with no origin prefix", () => {
    expect(photoSrc("/api/v1/employees/7/photo")).toBe("/api/v1/employees/7/photo");
  });

  it("keeps every candidate of a srcset as it comes", () => {
    expect(photoSrcSet("/api/v1/employees/7/photo?s=2x 2x, /api/v1/employees/7/photo?s=3x 3x")).toBe(
      "/api/v1/employees/7/photo?s=2x 2x, /api/v1/employees/7/photo?s=3x 3x",
    );
  });

  it("returns undefined for an empty srcset", () => {
    expect(photoSrcSet("")).toBeUndefined();
  });
});
