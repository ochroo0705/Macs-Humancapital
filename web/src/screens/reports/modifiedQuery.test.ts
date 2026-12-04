import { describe, expect, it } from "vitest";
import { isModifiedQuery } from "./modifiedQuery";

describe("isModifiedQuery", () => {
  it("an empty query on a bare clear address is not modified", () => {
    expect(isModifiedQuery("", "/reports/staff/")).toBe(false);
  });

  it("a filter on a bare clear address is modified", () => {
    expect(isModifiedQuery("q=a", "/reports/staff/")).toBe(true);
  });

  it("the same view as the clear address is not modified", () => {
    expect(isModifiedQuery("view=plain", "/reports/staff/?view=plain")).toBe(false);
  });

  it("a filter added to the clear view is modified", () => {
    expect(isModifiedQuery("view=plain&gender=M", "/reports/staff/?view=plain")).toBe(true);
  });

  it("the order of parameters does not matter", () => {
    expect(isModifiedQuery("b=2&a=1", "/reports/staff/?a=1&b=2")).toBe(false);
  });

  it("the order of repeated values of a multi-select filter does not matter", () => {
    expect(isModifiedQuery("gender=M&gender=F", "/reports/staff/?gender=F&gender=M")).toBe(false);
  });

  it("encoded and plus-encoded spaces compare equal", () => {
    expect(isModifiedQuery("q=a%20b", "/reports/staff/?q=a+b")).toBe(false);
  });

  it("a leading question mark on the query is accepted", () => {
    expect(isModifiedQuery("?q=a", "/reports/staff/?q=a")).toBe(false);
  });

  it("an empty value does not count as modified", () => {
    expect(isModifiedQuery("q=", "/reports/staff/")).toBe(false);
  });

  it("the batch position does not count as modified", () => {
    expect(isModifiedQuery("offset=50", "/reports/staff/")).toBe(false);
  });

  it("bare_address_is_neutral_even_when_clear_url_has_a_query", () => {
    expect(isModifiedQuery("", "/reports/staff/?view=plain")).toBe(false);
  });

  it("a batch position alone on a clear address with a query is neutral", () => {
    expect(isModifiedQuery("offset=50", "/reports/staff/?view=plain")).toBe(false);
  });

  it("a filter with no clear address to compare with is modified", () => {
    expect(isModifiedQuery("q=a", "")).toBe(true);
  });

  it("no filter and no clear address is not modified", () => {
    expect(isModifiedQuery("", "")).toBe(false);
  });
});
