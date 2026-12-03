// The letterhead mock as the company settings page draws it. A port of app/static/js/letterhead_preview.js (the
// classic script the Django pages still load): the same constants, the same fallbacks, the same line rules.
// Pure functions only; the React block draws the result with text nodes, never raw HTML.

const PAGE_MM = 210;
// Logo widths in mm, the same as models.LETTERHEAD_LOGO_MM. The mock scales them to the page width in percent.
const LOGO_MM: Record<string, number> = { small: 20, medium: 30, large: 45 };
const PLACES = ["left", "right", "top", "logo_only"];
const ALIGNS = ["left", "center", "right"];
const DEFAULT_PLACE = "left";
const DEFAULT_ALIGN = "left";
const DEFAULT_SIZE = "medium";

export type LetterheadMockValues = {
  logo_place?: string;
  text_align?: string;
  logo_size?: string;
  rule?: boolean;
};

export type LetterheadMockStyle = {
  classes: string[];
  place: string;
  textAlign: string;
  logoSize: string;
  logoWidthPct: number;
  showLogo: true;
  showText: boolean;
  rule: boolean;
};

function pick(list: readonly string[], value: string | undefined, fallback: string): string {
  return value !== undefined && list.includes(value) ? value : fallback;
}

// Values -> what the mock draws. Unknown or missing values fall back to the defaults; the rule is on only for true.
export function mockStyle(input?: LetterheadMockValues | null): LetterheadMockStyle {
  // Like the script's `values || {}`: a missing or null argument gives the defaults.
  const values: LetterheadMockValues = input || {};
  const place = pick(PLACES, values.logo_place, DEFAULT_PLACE);
  const align = pick(ALIGNS, values.text_align, DEFAULT_ALIGN);
  const size =
    values.logo_size !== undefined && Object.prototype.hasOwnProperty.call(LOGO_MM, values.logo_size)
      ? values.logo_size
      : DEFAULT_SIZE;
  const rule = values.rule === true;
  const classes = ["lh-mock", `lh-place-${place}`, `lh-align-${align}`, `lh-size-${size}`];
  if (rule) classes.push("lh-rule");
  return {
    classes,
    place,
    textAlign: align,
    logoSize: size,
    logoWidthPct: Math.round((LOGO_MM[size] / PAGE_MM) * 1000) / 10,
    showLogo: true,
    showText: place !== "logo_only",
    rule,
  };
}

// The letterhead lines as the PDF prints them: the company and director names replace their tokens, and a line
// that is empty afterwards is dropped (the same rule as CompanySettings.letterhead_text).
export function expandLines(raw: string, companyName: string, directorName: string): string[] {
  const lines: string[] = [];
  for (const line of String(raw || "").split(/\r?\n/)) {
    const text = line
      .split("{company_name}")
      .join(String(companyName || ""))
      .split("{director_name}")
      .join(String(directorName || ""))
      .trim();
    if (text) lines.push(text);
  }
  return lines;
}
