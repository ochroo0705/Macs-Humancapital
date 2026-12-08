import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

// npm test runs from web/, so process.cwd() is the web/ folder.
const componentsCss = readFileSync(resolve(process.cwd(), "src/styles/components.css"), "utf8");
const appCss = readFileSync(resolve(process.cwd(), "src/styles/app.css"), "utf8");

// Each ported rule is one line of components.css. Returns its declaration block, whitespace collapsed, or null if absent.
function declarations(source: string, selector: string): string | null {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const line = new RegExp(`^\\s*${escaped} \\{(.*)\\}\\s*$`, "m");
  const match = line.exec(source);
  return match ? match[1].replace(/\s+/g, " ").trim() : null;
}

const ported = [
  ".sec-title",
  ".card-hover",
  ".card-hover:hover",
  ".card-soft",
  "a.card-soft:hover",
  ".ptable.card-soft",
  ".tile-icon",
  ':root[data-theme="dark"] a.card-soft:hover',
  ".ptable",
  ".ptable > table",
  ".ptable th",
  ".ptable td",
  ".ptable tbody tr:first-child td",
  ".ptable .text-right",
  ".ptable thead th:first-child",
  ".ptable thead th:last-child",
  ".ptable-fit",
  ".ptable-fit thead th",
  ".ptable-fit thead th.sticky",
  ".seal",
  ':root[data-theme="dark"] .seal',
  'section[id^="tab-"] dl dt',
  ".tab",
  ".tab svg",
  ".tab:hover",
  ".tab::after",
  ".tab.tab-on",
  ".tab.tab-on svg",
  ".tab.tab-on::after",
];

describe("components.css", () => {
  it("has every ported rule on its own line with a declaration block", () => {
    for (const selector of ported) {
      expect(declarations(componentsCss, selector), selector).not.toBeNull();
    }
  });

  it("keeps the component rules in @layer components and the dark hover in @media screen", () => {
    const layerStart = componentsCss.indexOf("@layer components {");
    const screenStart = componentsCss.indexOf("@media screen {");
    expect(layerStart).toBeGreaterThanOrEqual(0);
    expect(screenStart).toBeGreaterThan(layerStart);
    expect(componentsCss.slice(layerStart, screenStart)).toContain(".card-soft {");
    expect(componentsCss.slice(screenStart)).toContain(':root[data-theme="dark"] a.card-soft:hover {');
  });

  it("is imported by app.css", () => {
    expect(appCss).toContain('@import "./components.css";');
  });
});
