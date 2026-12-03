// The education step: the repeating education rows (up to the server's cap). Heading and texts from apply.html.
import { FieldBox } from "./FieldBox";
import { RowsBox } from "./RowsBox";
import { keyOf, type ApplyFieldOut, type Row } from "./formState";

type Props = {
  rows: Row[];
  template: ApplyFieldOut[];
  max: number;
  errors: Record<string, string[]>;
  onSet: (path: string, value: string) => void;
  onAdd: () => void;
  onRemove: (index: number) => void;
};

export function EducationStep({ rows, template, max, errors, onSet, onAdd, onRemove }: Props) {
  return (
    <section className="grid gap-5">
      <h2 tabIndex={-1} className="text-xl font-semibold">
        Боловсрол
      </h2>
      <RowsBox
        kind="education"
        rows={rows}
        template={template}
        max={max}
        label="Боловсрол"
        onAdd={onAdd}
        onRemove={onRemove}
        renderField={(index, field) => {
          const path = `education.${index}.${keyOf(field.answers_path)}`;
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
    </section>
  );
}
