// The sticky bottom bar of the public form: the step number, the save status line, and Өмнөх / Дараах.
// Classes and texts copied from employees/selfform/apply.html (the data-stepper block).
type Props = {
  // The step shown, counted from 1; the bar reads «N / total».
  step: number;
  total: number;
  // The save status line (the autosave text); announced politely.
  status: string;
  onBack: () => void;
  onNext: () => void;
};

const BUTTON = "min-h-11 flex-1 rounded-lg px-4 py-2 text-base font-medium";

export function Stepper({ step, total, status, onBack, onNext }: Props) {
  return (
    <div className="sticky bottom-0 -mx-4 grid gap-2 border-t border-slate-200 bg-surface px-4 py-3">
      <div className="flex items-center justify-between gap-3">
        <p className="text-base font-medium text-slate-700">{`${step} / ${total}`}</p>
        <p className="text-sm text-slate-600" role="status" aria-live="polite">
          {status}
        </p>
      </div>
      <div className="flex gap-3">
        {step > 1 && (
          <button type="button" onClick={onBack} className={`${BUTTON} border border-slate-300 bg-surface hover:bg-slate-50`}>
            Өмнөх
          </button>
        )}
        {step < total && (
          <button type="button" onClick={onNext} className={`${BUTTON} bg-violet-600 text-white hover:bg-violet-700`}>
            Дараах
          </button>
        )}
      </div>
    </div>
  );
}
