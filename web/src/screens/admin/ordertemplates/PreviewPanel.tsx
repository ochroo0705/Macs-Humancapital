// The preview panel of the order template editor: the PDF of the unsaved document, drawn for one person, in an iframe.
// The PDF is a blob URL; the URL of the previous preview is revoked when a new one replaces it, and when the panel
// closes. A request that is overtaken by a newer one shows nothing (only the latest answer counts).
import { useEffect, useRef, useState } from "react";
import {
  previewOrderTemplate,
  PreviewError,
  type OrderTemplateEmployeeChoice,
} from "../../../api/adminOrderTemplates";
import type { EditorDoc } from "./editorDoc";

const AUTO_LABEL = "Автомат: эхний ажилтан";
const PICKER_LABEL = "Жишээ ажилтан";
const CLOSE_TEXT = "Хаах";
const LOADING_TEXT = "Урьдчилан харж байна…";
const NOTE_TEXT =
  "Талбарууд энэ ажилтны мэдээллээр бөглөгдөнө. Урьдчилан харахад тушаал, дугаар, бүртгэл хадгалагдахгүй. " +
  "Ажил эхлүүлэх тушаалаас бусад төрлийн тушаалын хүчинтэй өдрийг урьдчилан харахдаа ажилтны ажилд орсон огнооноос ойролцоогоор тооцно.";
const GENERIC_TEXT = "Хүсэлт амжилтгүй боллоо. Дахин оролдоно уу.";
const NETWORK_TEXT = "Сервертэй холбогдож чадсангүй. Интернэт холболтоо шалгаад дахин оролдоно уу.";
const SELECT_CLASS = "min-h-11 min-w-[14rem] rounded-lg border border-slate-300 bg-surface px-3 text-sm text-slate-800";
const BUTTON_CLASS =
  "inline-flex min-h-11 items-center rounded-lg border border-slate-300 bg-surface px-4 text-sm text-slate-800 hover:bg-slate-50";

export type PreviewPanelProps = {
  pk: number;
  // The unsaved document (what the page is showing now); null on a read-only template, which draws the stored file.
  doc: EditorDoc | null;
  showLetterhead: boolean;
  employeeChoices: OrderTemplateEmployeeChoice[];
  // «Хаах»: the page removes the panel (and with it the blob URL is revoked).
  onClose: () => void;
};

export function PreviewPanel({ pk, doc, showLetterhead, employeeChoices, onClose }: PreviewPanelProps) {
  const [employee, setEmployee] = useState("");
  const [state, setState] = useState("");
  const [src, setSrc] = useState<string | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  // The latest request's number: an older answer that arrives late is dropped.
  const latest = useRef(0);
  // The blob URL on screen, so it can be revoked when it is replaced or the panel goes away.
  const blobUrl = useRef<string | null>(null);

  const load = async (employeeValue: string) => {
    const mine = ++latest.current;
    setBusy(true);
    setErrors([]);
    setSrc(null);
    setState(LOADING_TEXT);
    try {
      const blob = await previewOrderTemplate(pk, {
        doc,
        employee_id: employeeValue === "" ? null : Number(employeeValue),
        show_letterhead: showLetterhead,
      });
      if (mine !== latest.current) return;
      const url = URL.createObjectURL(blob);
      const previous = blobUrl.current;
      blobUrl.current = url;
      setSrc(url);
      setState("");
      if (previous) URL.revokeObjectURL(previous);
    } catch (error) {
      if (mine !== latest.current) return;
      if (error instanceof PreviewError) {
        setErrors(error.messages.length > 0 ? error.messages : [GENERIC_TEXT]);
      } else {
        setErrors([error instanceof TypeError ? NETWORK_TEXT : GENERIC_TEXT]);
      }
      setState("");
    } finally {
      if (mine === latest.current) setBusy(false);
    }
  };

  // The first preview runs when the panel opens. The page mounts the panel again for each «Урьдчилан харах» press.
  useEffect(() => {
    void load("");
    return () => {
      // A request still in flight answers nothing once the panel is gone.
      latest.current += 1;
      if (blobUrl.current) {
        URL.revokeObjectURL(blobUrl.current);
        blobUrl.current = null;
      }
    };
    // Only on open and on close: a later change of the document is previewed by the next press or a new person.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const pick = (value: string) => {
    setEmployee(value);
    void load(value);
  };

  return (
    <section aria-label="Урьдчилан харах" className="space-y-3 rounded-xl border border-slate-200 bg-surface p-3">
      <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-sm text-slate-700">
          {PICKER_LABEL}
          <select
            value={employee}
            disabled={busy}
            onChange={(event) => pick(event.target.value)}
            className={SELECT_CLASS}
          >
            <option value="">{AUTO_LABEL}</option>
            {employeeChoices.map((choice) => (
              <option key={choice.pk} value={String(choice.pk)}>
                {choice.label}
              </option>
            ))}
          </select>
        </label>
        <button type="button" onClick={onClose} className={BUTTON_CLASS}>
          {CLOSE_TEXT}
        </button>
      </div>
      <p className="text-sm text-slate-600">{NOTE_TEXT}</p>
      {state ? <p className="text-sm text-slate-600">{state}</p> : null}
      {errors.length > 0 ? (
        <ul role="alert" className="space-y-1 rounded bg-red-50 p-2 text-sm text-red-700">
          {errors.map((message, index) => (
            <li key={index}>{message}</li>
          ))}
        </ul>
      ) : null}
      {src ? (
        <iframe
          title="Урьдчилан харах"
          src={src}
          className="h-[70vh] min-h-[24rem] w-full rounded border border-slate-200 bg-white"
        />
      ) : null}
    </section>
  );
}
