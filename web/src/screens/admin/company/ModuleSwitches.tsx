import type { ReactNode } from "react";
import type { CompanyFormOut, CompanyValues } from "../../../api/adminCompany";
import { Toggle } from "../../../widgets/Checkbox";

// One module of the form (its key, label, description, effects and stored state).
type CompanyModuleOut = CompanyFormOut["modules"][number];

// The module switches of the company settings page (docs/UI_RULES.md §2g). One Toggle per module, with its description
// under the label. While a switch is on, nothing more is shown; once it is turned off, the list of what will disappear
// opens under it, so the person sees the effect before saving. The page owns the values (module_<key>); a module with
// no value yet shows the stored state.

export interface ModuleSwitchesProps {
  modules: CompanyModuleOut[];
  values: CompanyValues;
  disabled?: boolean;
  onChange: (key: string, on: boolean) => void;
}

// The heading of the effects list. The same words as the module's help text in employees/company_form.py.
const EFFECTS_HEADING = "Унтраахад алга болох:";

function isOn(mod: CompanyModuleOut, values: CompanyValues): boolean {
  const value = values[`module_${mod.key}`];
  return typeof value === "boolean" ? value : mod.on;
}

export function ModuleSwitches({ modules, values, disabled = false, onChange }: ModuleSwitchesProps): ReactNode {
  return (
    <ul className="space-y-3">
      {modules.map((mod) => {
        const on = isOn(mod, values);
        return (
          <li key={mod.key}>
            <Toggle
              id={`module-${mod.key}`}
              checked={on}
              disabled={disabled}
              onChange={(next) => onChange(mod.key, next)}
              label={
                <span className="block py-2">
                  <span className="block font-medium text-slate-900">{mod.label}</span>
                  <span className="block text-xs text-slate-500">{mod.description}</span>
                </span>
              }
            />
            {!on && mod.effects.length > 0 ? (
              <div className="ml-14 mt-1 text-xs text-slate-600">
                <p className="font-medium">{EFFECTS_HEADING}</p>
                <ul className="list-disc pl-5">
                  {mod.effects.map((effect) => (
                    <li key={effect}>{effect}</li>
                  ))}
                </ul>
              </div>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
