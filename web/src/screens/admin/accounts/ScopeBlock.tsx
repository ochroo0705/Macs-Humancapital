import type { ReactNode } from "react";
import type { components } from "../../../api/schema";
import { Checkbox, Toggle } from "../../../widgets/Checkbox";

// The «Үзэх хүрээ» block of the admin user form (docs/UI_RULES.md, «Admin user form»). Labels and help texts are the
// ones of AccessScopeForm in app/accounts/admin.py. The parent owns the value; this block only reports the next one.
// Turning «Хязгаарлах» off hides the lists but keeps the stored ids, so turning it on again brings them back.

export type ScopeData = components["schemas"]["ScopeIO"];
export type NamedOption = components["schemas"]["NamedOptionOut"];

export interface ScopeBlockProps {
  value: ScopeData;
  branches: NamedOption[];
  departments: NamedOption[];
  onChange: (next: ScopeData) => void;
  error?: string[];
  disabled?: boolean;
}

const HELP = "mt-1 pl-1 text-sm text-slate-500";

function toggleId(ids: number[], id: number, on: boolean): number[] {
  const next = on ? [...ids, id] : ids.filter((x) => x !== id);
  return [...new Set(next)].sort((a, b) => a - b);
}

function IdList({
  legend,
  help,
  empty,
  options,
  ids,
  disabled,
  onToggle,
}: {
  legend: string;
  help: string;
  empty: string;
  options: NamedOption[];
  ids: number[];
  disabled: boolean;
  onToggle: (id: number, on: boolean) => void;
}): ReactNode {
  return (
    <fieldset disabled={disabled} className="min-w-0">
      <legend className="text-sm font-medium text-slate-800">{legend}</legend>
      <p className={HELP}>{help}</p>
      <div className="mt-1 max-h-72 overflow-y-auto rounded-lg border border-slate-200 bg-surface px-2">
        {options.length === 0 ? (
          <p className="py-2 text-sm text-slate-500">{empty}</p>
        ) : (
          options.map((option) => (
            <Checkbox
              key={option.id}
              label={option.name}
              checked={ids.includes(option.id)}
              disabled={disabled}
              onChange={(on) => onToggle(option.id, on)}
            />
          ))
        )}
      </div>
    </fieldset>
  );
}

export function ScopeBlock({
  value,
  branches,
  departments,
  onChange,
  error,
  disabled = false,
}: ScopeBlockProps): ReactNode {
  return (
    <section className="space-y-4">
      <div>
        <Toggle
          label="Хязгаарлах"
          checked={value.limited}
          disabled={disabled}
          onChange={(limited) => onChange({ ...value, limited })}
        />
        <p className={HELP}>
          Идэвхжүүлээд салбар, хэлтэс, баг сонгоогүй бол хэрэглэгч зөвхөн өөрийн бүртгэлийг харна. Админ эрхтэй
          хэрэглэгч хэзээ ч хязгаарлагдахгүй.
        </p>
      </div>

      {value.limited ? (
        <div className="space-y-4">
          <IdList
            legend="Салбар"
            help="Сонгосон салбарын ажилтнууд."
            empty="Салбар бүртгэгдээгүй."
            options={branches}
            ids={value.branch_ids}
            disabled={disabled}
            onToggle={(id, on) => onChange({ ...value, branch_ids: toggleId(value.branch_ids, id, on) })}
          />
          <IdList
            legend="Хэлтэс"
            help="Сонгосон хэлтсийн ажилтнууд."
            empty="Хэлтэс бүртгэгдээгүй."
            options={departments}
            ids={value.department_ids}
            disabled={disabled}
            onToggle={(id, on) => onChange({ ...value, department_ids: toggleId(value.department_ids, id, on) })}
          />
          <div>
            <Checkbox
              label="Дэд хэлтсүүдийг оролцуулах"
              checked={value.include_sub_departments}
              disabled={disabled}
              onChange={(include_sub_departments) => onChange({ ...value, include_sub_departments })}
            />
            <p className={HELP}>Хэлтэс сонгосон бол түүний дэд хэлтсийн ажилтнуудыг ч харуулна.</p>
          </div>
          <div>
            <Checkbox
              label="Миний удирдлаган дахь ажилтнууд"
              checked={value.own_team}
              disabled={disabled}
              onChange={(own_team) => onChange({ ...value, own_team })}
            />
            <p className={HELP}>Энэ хэрэглэгч удирдаж буй ажилтнуудыг харна.</p>
          </div>
        </div>
      ) : null}

      {error && error.length > 0 ? (
        <div role="alert" className="space-y-1">
          {error.map((line, i) => (
            <p key={i} className="text-sm text-red-600">
              {line}
            </p>
          ))}
        </div>
      ) : null}
    </section>
  );
}
