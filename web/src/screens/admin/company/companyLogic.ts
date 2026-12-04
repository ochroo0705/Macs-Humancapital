import type { CompanyFormOut, CompanyValues } from "../../../api/adminCompany";

// The stored values of the page, as the save sends them: every field's value and module_<key> from the modules list.
export function valuesOf(form: CompanyFormOut): CompanyValues {
  const values: CompanyValues = {};
  for (const section of form.sections) {
    for (const field of section.fields) {
      values[field.name] = field.value;
    }
  }
  for (const mod of form.modules) {
    values[`module_${mod.key}`] = mod.on;
  }
  return values;
}

// The section key of the first field with an error, in the order of form.sections. The section table comes only from
// the form, so it cannot drift from the server. An error on a name that no section shows (a stray or unknown key)
// is skipped: it has no section to scroll to, and the page shows it as a form-level message instead. Returns null
// when no field of the form has an error.
export function firstErrorSection(form: CompanyFormOut, errors: Record<string, string[]>): string | null {
  const hasError = (name: string) => (errors[name]?.length ?? 0) > 0;
  for (const section of form.sections) {
    if (section.fields.some((field) => hasError(field.name))) return section.key;
  }
  return null;
}
