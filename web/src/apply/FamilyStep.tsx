// The family step: the family rows (up to the cap) and the emergency-contact block under them. Texts from apply.html.
import { FieldBox } from "./FieldBox";
import { RowsBox } from "./RowsBox";
import { keyOf, type ApplyFieldOut, type Row } from "./formState";

type Props = {
  rows: Row[];
  template: ApplyFieldOut[];
  max: number;
  contactFields: ApplyFieldOut[];
  // The typed emergency-contact values, keyed by the last part of the answers path.
  values: Record<string, string>;
  errors: Record<string, string[]>;
  onSet: (path: string, value: string) => void;
  onAdd: () => void;
  onRemove: (index: number) => void;
};

export function FamilyStep({ rows, template, max, contactFields, values, errors, onSet, onAdd, onRemove }: Props) {
  return (
    <section className="grid gap-5">
      <h2 tabIndex={-1} className="text-xl font-semibold">
        Гэр бүл
      </h2>
      <RowsBox
        kind="family"
        rows={rows}
        template={template}
        max={max}
        label="Гэр бүлийн гишүүн"
        onAdd={onAdd}
        onRemove={onRemove}
        renderField={(index, field) => {
          const path = `family.${index}.${keyOf(field.answers_path)}`;
          return (
            <FieldBox
              field={field}
              value={rows[index]?.[keyOf(field.answers_path)] ?? ""}
              errors={errors[path] ?? []}
              onChange={(value) => onSet(path, value)}
            />
          );
        }}
      />
      <div className="grid gap-4 border-t border-slate-200 pt-8">
        <h3 className="text-lg font-semibold">Яаралтай үед холбогдох хүн</h3>
        <p className="text-base text-slate-600">Заавал биш. Бөглөсөн бол төрөл, нэр, хамаарлыг нь бөглөнө.</p>
        {contactFields.map((field) => (
          <FieldBox
            key={field.answers_path}
            field={field}
            value={values[keyOf(field.answers_path)] ?? ""}
            errors={errors[field.answers_path] ?? []}
            onChange={(value) => onSet(field.answers_path, value)}
          />
        ))}
      </div>
    </section>
  );
}
