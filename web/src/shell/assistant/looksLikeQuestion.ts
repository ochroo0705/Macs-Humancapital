// The port of app/assistant/services.py looks_like_question: a text reads as a question when it ends with "?", ends with
// the word вэ or бэ, or starts with a question word. The text is folded first (foldText, the port of
// employees.palette._fold), and a trailing "." or "!" is ignored.

// services.py _QUESTION_WORDS and _QUESTION_ENDINGS (the words are folded before comparing, the endings are as written).
const QUESTION_WORDS = ["яаж", "хаана", "хаанаас", "хэрхэн", "яах"];
const QUESTION_ENDINGS = ["вэ", "бэ"];

// The port of employees.palette._fold (logs.foldtext.fold): Python's casefold(), then ө read as о and ү as у. JavaScript
// has no casefold(); toLowerCase() matches it for Cyrillic, and the one full-casefold case that differs for Latin text
// (ß folds to ss) is added by hand.
export function foldText(text: string): string {
  return text.toLowerCase().replace(/ß/g, "ss").replace(/ө/g, "о").replace(/ү/g, "у");
}

export function isQuestion(text: string): boolean {
  // Python: _fold(q.strip().rstrip(".!")). Trailing "." and "!" are removed; the fold does not touch them.
  const folded = foldText(text.trim().replace(/[.!]+$/, ""));
  const words = folded.split(/\s+/).filter((word) => word !== "");
  if (words.length === 0) return false;
  if (folded.endsWith("?") || QUESTION_ENDINGS.includes(words[words.length - 1])) return true;
  return QUESTION_WORDS.map(foldText).includes(words[0]);
}
