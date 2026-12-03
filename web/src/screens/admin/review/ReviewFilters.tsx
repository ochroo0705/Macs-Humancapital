import type { ReviewFilterOut } from "../../../api/adminReview";

// The filter selects of a review list (UI_RULES.md section 4e). Each select is one filter; its first option «Бүгд» is
// the filter not applied. A change goes to the page, which writes the address and clears the ticks.
export interface ReviewFiltersProps {
  filters: ReviewFilterOut[];
  values: Record<string, string>;
  onChange: (name: string, value: string) => void;
}

const SELECT = "min-h-11 min-w-40 rounded-lg border border-slate-300 bg-surface px-3 py-2 text-sm text-slate-800";

export function ReviewFilters({ filters, values, onChange }: ReviewFiltersProps) {
  if (filters.length === 0) return null;
  return (
    <div className="mt-4 flex flex-wrap gap-3">
      {filters.map((filter) => {
        const id = `review-filter-${filter.name}`;
        return (
          <div key={filter.name} className="flex flex-col gap-1">
            <label htmlFor={id} className="text-sm text-slate-500">
              {filter.label}
            </label>
            <select
              id={id}
              className={SELECT}
              value={values[filter.name] ?? ""}
              onChange={(event) => onChange(filter.name, event.target.value)}
            >
              <option value="">Бүгд</option>
              {filter.choices.map((choice) => (
                <option key={choice.value} value={choice.value}>
                  {choice.label}
                </option>
              ))}
            </select>
          </div>
        );
      })}
    </div>
  );
}
