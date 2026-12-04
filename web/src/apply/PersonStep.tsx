// The first step of the public form: the person fields and the photo box. Classes and texts copied from
// employees/selfform/apply.html. The photo is a File kept by the caller, never part of the autosaved values.
import { FieldBox } from "./FieldBox";
import { keyOf, type ApplyFieldOut } from "./formState";
import { MSG_NO_FILE } from "./messages";

type Props = {
  fields: ApplyFieldOut[];
  // The typed person values, keyed by the last part of the answers path (family_name).
  values: Record<string, string>;
  // The error lines by answers path, from the last refused send.
  errors: Record<string, string[]>;
  hasPhoto: boolean;
  photo: File | null;
  onSet: (path: string, value: string) => void;
  onPhoto: (file: File | null) => void;
};

const PICK =
  "inline-flex min-h-11 cursor-pointer items-center rounded-lg border border-slate-300 bg-surface px-4 text-base font-medium hover:bg-slate-50 focus-within:ring-2 focus-within:ring-violet-600";

export function PersonStep({ fields, values, errors, hasPhoto, photo, onSet, onPhoto }: Props) {
  return (
    <section className="grid gap-5">
      <h2 tabIndex={-1} className="text-xl font-semibold">
        Хувийн мэдээлэл
      </h2>
      {fields.map((field) => (
        <FieldBox
          key={field.answers_path}
          field={field}
          value={values[keyOf(field.answers_path)] ?? ""}
          errors={errors[field.answers_path] ?? []}
          onChange={(value) => onSet(field.answers_path, value)}
        />
      ))}
      <div className="grid gap-2">
        <h3 className="text-lg font-semibold">Зураг</h3>
        <p className="text-base text-slate-600">Заавал биш. JPEG эсвэл PNG, 5 МБ-аас ихгүй.</p>
        {hasPhoto && (
          <p className="text-base text-slate-600">Одоогийн зураг хадгалагдсан байна. Шинэ зураг оруулбал солигдоно.</p>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <label className={PICK}>
            Файл сонгох
            {/* Keyed by the chosen file, so a cleared choice (after a refusal) clears the box too. */}
            <input
              key={photo ? `${photo.name}:${photo.size}` : "none"}
              type="file"
              name="photo"
              accept="image/jpeg,image/png"
              className="sr-only"
              onChange={(event) => onPhoto(event.target.files?.[0] ?? null)}
            />
          </label>
          <span className="text-base text-slate-600">{photo ? photo.name : MSG_NO_FILE}</span>
        </div>
      </div>
    </section>
  );
}
