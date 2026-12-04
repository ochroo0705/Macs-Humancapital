// isQuestion: the port of app/assistant/services.py looks_like_question. The cases from test_services.py
// (test_looks_like_question) are copied as literals; the rest pin the fold (employees.palette._fold, that is
// logs.foldtext.fold: casefold, then ө read as о and ү as у) and the trailing "." or "!" that is ignored.
import { describe, expect, it } from "vitest";
import { foldText, isQuestion } from "./looksLikeQuestion";

describe("isQuestion (the Python test cases, copied)", () => {
  it.each([
    ["яаж чөлөө бүртгэх вэ", true],
    ["хаанаас чөлөө бүртгэх вэ", true],
    ["чөлөө?", true],
    ["Яаж", true],
    ["Болд", false],
    ["чолоо буртгэх", false],
    ["бүртгэх вэ.", true],
    ["Болд.", false],
  ])("%s -> %s", (text, expected) => {
    expect(isQuestion(text)).toBe(expected);
  });
});

describe("isQuestion", () => {
  it("is true for text ending with ?", () => {
    expect(isQuestion("Чөлөө бүртгэх?")).toBe(true);
    expect(isQuestion("Чөлөө?!")).toBe(true);
  });

  it("is true for text ending with the word вэ or бэ, in any case", () => {
    expect(isQuestion("чөлөө бүртгэх вэ")).toBe(true);
    expect(isQuestion("ЧӨЛӨӨ БҮРТГЭХ ВЭ")).toBe(true);
    expect(isQuestion("тийм бэ")).toBe(true);
    expect(isQuestion("тийм бэ!")).toBe(true);
  });

  it("is false when вэ is only part of a word at the end", () => {
    expect(isQuestion("хэвэ")).toBe(false);
    expect(isQuestion("чөлөө вэлээ")).toBe(false);
  });

  it("is true for text starting with a question word, in any case", () => {
    expect(isQuestion("яаж")).toBe(true);
    expect(isQuestion("Хаана чөлөө байна")).toBe(true);
    expect(isQuestion("ХААНААС авах")).toBe(true);
    expect(isQuestion("хэрхэн бүртгэх")).toBe(true);
    expect(isQuestion("Яах вэ гэдгийг хэл")).toBe(true);
  });

  it("is false when a question word is only the start of the first word", () => {
    expect(isQuestion("яажээ чөлөө")).toBe(false);
  });

  it("ignores a trailing . or ! when it reads the ending", () => {
    expect(isQuestion("чөлөө бүртгэх вэ.")).toBe(true);
    expect(isQuestion("чөлөө бүртгэх вэ!")).toBe(true);
    expect(isQuestion("Болд!")).toBe(false);
    expect(isQuestion("  Болд.  ")).toBe(false);
  });

  it("is false for a statement with no question mark, ending or question word", () => {
    expect(isQuestion("Болд")).toBe(false);
    expect(isQuestion("чөлөө хаана байна")).toBe(false);
  });

  it("is false for the empty string and for only punctuation", () => {
    expect(isQuestion("")).toBe(false);
    expect(isQuestion("   ")).toBe(false);
    expect(isQuestion(".!")).toBe(false);
  });
});

describe("foldText (employees.palette._fold)", () => {
  it("case-folds and reads ө as о and ү as у", () => {
    expect(foldText("Өгөгдөл ҮҮ")).toBe("огогдол уу");
  });

  it("folds a German sharp s as Python casefold does", () => {
    expect(foldText("STRAßE")).toBe("strasse");
  });
});
