// Port of app/employees/templates/employees/import_steps.html: the four-step row of the staff import wizard. The current
// step is violet with aria-current="step"; the others are grey. Texts are copied from the template.
const STEPS = ["1. Файл оруулах", "2. Багана холбох", "3. Урьдчилан харах", "4. Импорт"];

export function ImportSteps({ step }: { step: 1 | 2 | 3 | 4 }) {
  return (
    <ol className="mb-6 flex flex-wrap gap-2 text-sm" aria-label="Импортын алхамууд">
      {STEPS.map((label, index) => {
        const current = index + 1 === step;
        return (
          <li
            key={label}
            className={
              current
                ? "rounded-full px-3 py-1 bg-violet-600 text-white"
                : "rounded-full px-3 py-1 bg-slate-200 text-slate-700"
            }
            aria-current={current ? "step" : undefined}
          >
            {label}
          </li>
        );
      })}
    </ol>
  );
}
