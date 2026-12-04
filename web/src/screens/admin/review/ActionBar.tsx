import type { ReviewActionOut } from "../../../api/adminReview";

// The bulk action bar of a review list (UI_RULES.md section 4, «<action> сонгосонд (N)»). It shows only when the list has
// actions and at least one row is ticked. An action with a confirm text asks first, inline: the question and «Тийм» /
// «Болих» take the place of the buttons, and nothing is sent until «Тийм».
export interface ActionBarProps {
  actions: ReviewActionOut[];
  count: number;
  // The action waiting for its confirm answer, or null.
  asking: ReviewActionOut | null;
  busy: boolean;
  onPick: (action: ReviewActionOut) => void;
  onAnswer: (yes: boolean) => void;
}

const BUTTON =
  "inline-flex min-h-11 items-center rounded-lg border border-slate-300 bg-surface px-4 py-2 text-sm hover:bg-violet-50 disabled:opacity-40 disabled:hover:bg-transparent";
const PRIMARY =
  "inline-flex min-h-11 items-center rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700 disabled:opacity-40";

export function ActionBar({ actions, count, asking, busy, onPick, onAnswer }: ActionBarProps) {
  if (actions.length === 0 || count === 0) return null;

  if (asking !== null) {
    return (
      <div role="group" aria-label="Баталгаажуулах" className="mt-4 flex flex-wrap items-center gap-3">
        <p className="mr-auto text-sm text-slate-800">{asking.confirm}</p>
        <button type="button" className={BUTTON} onClick={() => onAnswer(false)}>
          Болих
        </button>
        <button type="button" className={PRIMARY} disabled={busy} onClick={() => onAnswer(true)}>
          Тийм
        </button>
      </div>
    );
  }

  return (
    <div className="mt-4 flex flex-wrap gap-2">
      {actions.map((action) => (
        <button key={action.name} type="button" className={BUTTON} disabled={busy} onClick={() => onPick(action)}>
          {`${action.label} сонгосонд (${count})`}
        </button>
      ))}
    </div>
  );
}
