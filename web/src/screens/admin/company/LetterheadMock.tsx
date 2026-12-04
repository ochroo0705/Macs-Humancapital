import type { ReactNode } from "react";
import type { CompanyValues } from "../../../api/adminCompany";
import { expandLines, mockStyle, type LetterheadMockValues } from "../../../lib/letterheadMock";

// The paper picture of the letterhead (docs/UI_RULES.md §4f-2). It stands for paper, so it is white in both themes
// and its text is dark. Only React text nodes are drawn: a name or a line can never become markup. The box «Лого»
// stands for the logo; the logo itself is never shown here.

export interface LetterheadMockProps {
  values: CompanyValues;
  // The typed (unsaved) company and director names, read from the name boxes of the page.
  companyName: string;
  directorName: string;
}

// A value as a string, or undefined when it is not one (a boolean or a list is never a text box).
export function textValue(value: string | boolean | string[] | undefined): string | undefined {
  return typeof value === "string" ? value : undefined;
}

// The page's letterhead_* field names -> the names the mock reads (the same as the Django preview script).
function presets(values: CompanyValues): LetterheadMockValues {
  return {
    logo_place: textValue(values.letterhead_logo_place),
    text_align: textValue(values.letterhead_text_align),
    logo_size: textValue(values.letterhead_logo_size),
    rule: values.letterhead_rule === true,
  };
}

export function LetterheadMock({ values, companyName, directorName }: LetterheadMockProps): ReactNode {
  const style = mockStyle(presets(values));
  const lines = expandLines(textValue(values.letterhead_lines) ?? "", companyName, directorName);

  return (
    <div role="img" aria-label="Тушаалын дээд хэсгийн урьдчилсан харагдац" className={style.classes.join(" ")}>
      <div className="lh-logo" style={{ width: `${style.logoWidthPct}%` }}>
        Лого
      </div>
      {style.showText ? (
        <div className="lh-text">
          {lines.length > 0 ? (
            lines.map((line, index) => <p key={index}>{line}</p>)
          ) : (
            <p className="lh-empty">Хаяг, утасны мөр хоосон байна</p>
          )}
        </div>
      ) : null}
    </div>
  );
}
