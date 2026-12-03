import { useEffect, useRef, useState, type ChangeEvent, type ReactNode } from "react";
import type { CompanyField, CompanyFormOut, CompanyValues } from "../../../api/adminCompany";
import { Checkbox } from "../../../widgets/Checkbox";
import { CompanyFields } from "./CompanyFields";
import { LetterheadMock, textValue } from "./LetterheadMock";

// The letterhead section of the company settings page (docs/UI_RULES.md §4f-2). One column holds the logo box and the
// seven letterhead fields; a second, sticky column (lg and up) holds the live preview. On a phone the preview comes
// first, above the fields. The logo is a file: it is checked here (2 MB) before it is sent, and «Лого устгах» is
// unreachable while a new file is chosen, because the server refuses a new file and a clear together.

const MAX_LOGO_BYTES = 2 * 1024 * 1024;
const LOGO_TOO_BIG = "Лого 2 МБ-аас ихгүй байх ёстой.";
const PREVIEW_HELP =
  "Лого зурагт харагдахгүй, оронд нь «Лого» гэж харагдана. Тохиргоо өөрчлөгдөх бүрт урьдчилсан харагдах хэсэг шинэчлэгдэнэ.";
const FILE_BUTTON_BASE =
  "inline-flex min-h-11 items-center rounded-lg border border-slate-300 bg-surface px-4 text-sm focus-within:ring-2 focus-within:ring-violet-600";
const FILE_BUTTON_ON = `${FILE_BUTTON_BASE} cursor-pointer hover:bg-slate-50`;
const FILE_BUTTON_OFF = `${FILE_BUTTON_BASE} cursor-not-allowed opacity-60`;
const SIZE_ERROR_ID = "letterhead-logo-size-error";
const SERVER_ERROR_ID = "letterhead-logo-server-error";

export interface LetterheadBlockProps {
  // The section's fields, in order; the logo field is the one of kind "file".
  fields: CompanyField[];
  values: CompanyValues;
  // The messages of the last refused save, by field name.
  errors: Record<string, string[]>;
  disabled: boolean;
  // The stored logo: has_logo and the file's name, as the server last answered.
  form: Pick<CompanyFormOut, "has_logo" | "logo_name">;
  logo: File | null;
  logoClear: boolean;
  onChange: (name: string, value: string | boolean) => void;
  onLogo: (file: File | null) => void;
  onLogoClear: (on: boolean) => void;
}

function str(value: string | boolean | string[] | undefined): string {
  return textValue(value) ?? "";
}

export function LetterheadBlock({
  fields,
  values,
  errors,
  disabled,
  form,
  logo,
  logoClear,
  onChange,
  onLogo,
  onLogoClear,
}: LetterheadBlockProps): ReactNode {
  // The client-side size refusal: shown under the box, and the file is not passed on.
  const [tooBig, setTooBig] = useState(false);
  const logoErrors = errors.letterhead_logo ?? [];
  // Clear is unreachable with no stored logo, and while a new file is chosen (the server refuses both together).
  const clearOff = disabled || !form.has_logo || logo !== null;
  const fileInput = useRef<HTMLInputElement>(null);
  // The browser keeps the chosen file in the input. When the page drops the file (after a saved response), the input is
  // emptied too, so choosing the same file again fires a change.
  useEffect(() => {
    if (logo === null && fileInput.current) fileInput.current.value = "";
  }, [logo]);

  // Ticking clear is refused here too, not only by the disabled box: a clear with no stored logo or with a file chosen
  // is never passed on. Unticking is always allowed.
  function changeClear(on: boolean): void {
    if (on && clearOff) return;
    onLogoClear(on);
  }

  function pickLogo(event: ChangeEvent<HTMLInputElement>): void {
    const file = event.target.files?.[0] ?? null;
    if (file === null) {
      // A cancelled dialog clears the choice in the browser, so the page drops it too.
      setTooBig(false);
      event.target.value = "";
      onLogo(null);
      return;
    }
    if (file.size > MAX_LOGO_BYTES) {
      setTooBig(true);
      // Empty the input so the refused file is not shown as chosen.
      event.target.value = "";
      return;
    }
    setTooBig(false);
    onLogo(file);
    onLogoClear(false);
  }

  let storedLine = "Лого оруулаагүй";
  if (form.has_logo) storedLine = form.logo_name ? `Лого оруулсан: ${form.logo_name}` : "Лого оруулсан";
  const describedBy = [tooBig ? SIZE_ERROR_ID : "", logoErrors.length > 0 ? SERVER_ERROR_ID : ""]
    .filter((id) => id !== "")
    .join(" ") || undefined;
  const logoBox = (
    <div className="space-y-2 text-sm">
      <p className="block">Лого</p>
      <p className="text-slate-600">{storedLine}</p>
      {logo ? <p className="break-all text-slate-800">{logo.name}</p> : null}
      <label className={disabled ? FILE_BUTTON_OFF : FILE_BUTTON_ON}>
        Файл сонгох
        <input
          type="file"
          ref={fileInput}
          name="letterhead_logo"
          accept="image/png,image/jpeg"
          disabled={disabled}
          aria-invalid={logoErrors.length > 0 || tooBig || undefined}
          aria-describedby={describedBy}
          className="sr-only"
          onChange={pickLogo}
        />
      </label>
      {tooBig ? (
        <span id={SIZE_ERROR_ID} role="alert" className="block text-xs text-red-600">
          {LOGO_TOO_BIG}
        </span>
      ) : null}
      {logoErrors.length > 0 ? (
        <div id={SERVER_ERROR_ID}>
          {logoErrors.map((message, index) => (
            <span key={index} className="block text-xs text-red-600">
              {message}
            </span>
          ))}
        </div>
      ) : null}
      <Checkbox
        id="company-field-letterhead_logo_clear"
        checked={logoClear}
        onChange={changeClear}
        label="Лого устгах"
        disabled={clearOff}
      />
    </div>
  );

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="lg:col-start-2 lg:row-start-1 lg:sticky lg:self-start" style={{ top: "var(--company-nav-top, 4rem)" }}>
        <LetterheadMock values={values} companyName={str(values.name)} directorName={str(values.director_name)} />
        <p className="mt-2 text-xs text-slate-500">{PREVIEW_HELP}</p>
      </div>
      <div className="space-y-4 lg:col-start-1 lg:row-start-1">
        {logoBox}
        <CompanyFields fields={fields} values={values} errors={errors} disabled={disabled} onChange={onChange} />
      </div>
    </div>
  );
}
