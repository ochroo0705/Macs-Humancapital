// A repeating block (education or family): numbered rows, a remove button on each, and an add button that
// disappears at the cap. Classes and texts copied from employees/selfform/_row.html and apply.html.
import { Fragment, useEffect, useRef, type ReactNode } from "react";
import { keyOf, type ApplyFieldOut, type Row } from "./formState";

type Props = {
  kind: "education" | "family";
  rows: Row[];
  // The fields of one blank row (the server's template row).
  template: ApplyFieldOut[];
  max: number;
  // The block's title word, e.g. «Боловсрол»: rows read «Боловсрол 1», the add button «+ Боловсрол нэмэх».
  label: string;
  onAdd: () => void;
  onRemove: (index: number) => void;
  // Draws one field of one row; the caller builds the FieldBox with its value and change handler.
  renderField: (index: number, field: ApplyFieldOut) => ReactNode;
};

const ADD =
  "min-h-11 rounded-lg border border-slate-300 bg-surface px-4 py-2 text-base font-medium hover:bg-slate-50";
const REMOVE = "min-h-11 rounded-lg px-3 text-base text-red-600 hover:bg-red-50";

export function RowsBox({ kind, rows, template, max, label, onAdd, onRemove, renderField }: Props) {
  const box = useRef<HTMLDivElement>(null);
  // The row count a pending add should produce; the new row takes focus once that count is on screen.
  const pending = useRef<number | null>(null);

  useEffect(() => {
    if (pending.current === null) return;
    const expected = pending.current;
    pending.current = null;
    if (rows.length !== expected) return;
    const rowEls = box.current?.querySelectorAll<HTMLElement>("[data-row]");
    const last = rowEls && rowEls.length > 0 ? rowEls[rowEls.length - 1] : null;
    last?.querySelector<HTMLElement>("input, select, textarea")?.focus();
  }, [rows.length]);

  function add() {
    pending.current = rows.length + 1;
    onAdd();
  }

  return (
    <div className="grid gap-4">
      <div ref={box} className="grid gap-4" data-rows={kind}>
        {rows.map((_, i) => (
          <div key={i} className="grid gap-4 rounded-lg border border-slate-200 bg-surface p-4" data-row data-index={i}>
            <div className="flex items-center justify-between gap-3">
              <p className="text-base font-semibold">{`${label} ${i + 1}`}</p>
              <button
                type="button"
                onClick={() => onRemove(i)}
                aria-label={`Устгах: ${label} ${i + 1}`}
                className={REMOVE}
              >
                Устгах
              </button>
            </div>
            {template.map((field) => (
              <Fragment key={keyOf(field.answers_path)}>{renderField(i, field)}</Fragment>
            ))}
          </div>
        ))}
      </div>
      {rows.length < max && (
        <button type="button" onClick={add} className={ADD}>
          {`+ ${label} нэмэх`}
        </button>
      )}
    </div>
  );
}
