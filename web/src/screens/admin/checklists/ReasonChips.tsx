import { Checkbox } from "../../../widgets/Checkbox";

// The reasons of a template (docs/UI_RULES.md §2g): one tick box per reason of the chosen kind, drawn with Checkbox.
// The page passes only that kind's choices (visibleReasons), so the other kind's reasons never show. A ticked reason
// keeps the order of the choices. With nothing ticked, the hint says the template then covers every case of the kind.

const HINT = "Хоосон бол энэ төрлийн бүх тохиолдолд ашиглана.";

export interface ReasonChipsProps {
  // [value, label] pairs of the chosen kind, in the form's order.
  choices: [string, string][];
  // The ticked reason values.
  value: string[];
  onChange: (next: string[]) => void;
  disabled?: boolean;
}

export function ReasonChips({ choices, value, onChange, disabled = false }: ReasonChipsProps) {
  // The next ticks, in the order of the choices: the reason toggled to `on`, the others as they are.
  const toggle = (reason: string, on: boolean) => {
    onChange(choices.map(([v]) => v).filter((v) => (v === reason ? on : value.includes(v))));
  };

  return (
    <div>
      <div className="flex flex-col gap-1 rounded-lg border border-slate-200 bg-surface p-2">
        {choices.map(([reason, label]) => (
          <Checkbox
            key={reason}
            id={`reason-${reason}`}
            checked={value.includes(reason)}
            disabled={disabled}
            label={label}
            onChange={(on) => toggle(reason, on)}
          />
        ))}
      </div>
      {value.length === 0 ? <p className="mt-1 text-xs text-slate-500">{HINT}</p> : null}
    </div>
  );
}
