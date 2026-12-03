// The field side panel of the order template editor: the fields that fill for this order type, in their groups, and
// the rest in one closed group at the end. A click inserts the field at the cursor (the parent does the insert).
import type { FieldInfo } from "./editorDoc";

export type FieldGroup = { group: string; items: FieldInfo[] };

type Props = {
  groups: FieldGroup[];
  otherFields: FieldInfo[];
  disabled: boolean;
  onPick: (name: string) => void;
};

const BUTTON_BASE =
  "min-h-11 rounded-full border px-3 text-left text-sm hover:border-slate-700 disabled:cursor-not-allowed disabled:opacity-50";
const BUTTON_FIT = `${BUTTON_BASE} border-sky-300 bg-sky-50 text-slate-800`;
const BUTTON_OTHER = `${BUTTON_BASE} border-dashed border-slate-400 bg-transparent text-slate-700`;
const SUMMARY = "min-h-11 cursor-pointer py-2 text-sm font-medium text-slate-800";

export function FieldPanel({ groups, otherFields, disabled, onPick }: Props) {
  return (
    <aside aria-label="Талбарууд" className="grid content-start gap-2 rounded-xl border border-slate-200 bg-surface p-3">
      <h2 className="text-[15px] font-semibold text-slate-800">Талбарууд</h2>
      {groups.length === 0 ? <p className="text-sm text-slate-500">Энэ төрөлд тохирох талбар алга.</p> : null}
      {groups.map((g, i) => (
        <details key={g.group} open={i === 0} className="border-t border-slate-200 pt-1">
          <summary className={SUMMARY}>{g.group}</summary>
          <div className="flex flex-wrap gap-1.5 pb-2 pt-1">
            {g.items.map((f) => (
              <FieldButton key={f.name} field={f} className={BUTTON_FIT} disabled={disabled} onPick={onPick} />
            ))}
          </div>
        </details>
      ))}
      {otherFields.length > 0 ? (
        <details className="border-t border-slate-200 pt-1">
          <summary className={SUMMARY}>Бусад төрлийн талбар</summary>
          <div className="flex flex-wrap gap-1.5 pb-2 pt-1">
            {otherFields.map((f) => (
              <FieldButton key={f.name} field={f} className={BUTTON_OTHER} disabled={disabled} onPick={onPick} />
            ))}
          </div>
        </details>
      ) : null}
    </aside>
  );
}

function FieldButton({
  field,
  className,
  disabled,
  onPick,
}: {
  field: FieldInfo;
  className: string;
  disabled: boolean;
  onPick: (name: string) => void;
}) {
  return (
    <button
      type="button"
      title={field.meaning || undefined}
      disabled={disabled}
      onClick={() => onPick(field.name)}
      className={className}
    >
      {field.label}
    </button>
  );
}
