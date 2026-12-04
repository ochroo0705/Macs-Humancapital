// The order template editor page (/admin-app/order-templates/:pk/, docs/UI_RULES.md §4j): a Tiptap page of the Word
// template on the left, the field panel beside it (under it on a phone), the locked letterhead above, and the preview
// panel under the page. The page holds the typed document; a save, a reset or an upload that the server accepts makes
// the page load the server's copy again (the editor is remounted with the server document).
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import type { CompanyValues } from "../../../api/adminCompany";
import {
  downloadUrl,
  useOrderTemplatePage,
  useResetOrderTemplate,
  useSaveOrderTemplate,
  useUploadOrderTemplate,
  type OrderTemplatePageOut,
} from "../../../api/adminOrderTemplates";
import type { ApiFailure } from "../../../api/mutate";
import { AppLink } from "../../../lib/AppLink";
import { LEAVE_MESSAGE, LEAVE_OK, useUnsavedFlag, useUnsavedGuard } from "../../../lib/unsaved";
import { useParams } from "react-router";
import { Forbidden, NotFound } from "../../../routes/ErrorPage";
import { Checkbox } from "../../../widgets/Checkbox";
import { confirm } from "../../../widgets/confirm";
import { LetterheadMock } from "../company/LetterheadMock";
import { FieldPanel } from "./FieldPanel";
import { isDirty, type EditorDoc } from "./editorDoc";
import { OrderDocEditor, type OrderDocEditorHandle } from "./OrderDocEditor";
import { PreviewPanel } from "./PreviewPanel";

const LIST_PATH = "/admin-app/order-templates/";
const COMPANY_PATH = "/admin-app/company/";
const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const LOADING = "Ачаалж байна…";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const BACK_TEXT = "Загварын жагсаалт руу буцах";
const SWITCH_TEXT = "Бланк харуулах";
const PREVIEW_TEXT = "Урьдчилан харах";
const SAVE_TEXT = "Хадгалах";
const SAVING_TEXT = "Хадгалж байна…";
const SAVED_TEXT = "Хадгалагдлаа.";
const DOWNLOAD_TEXT = "Word болгон татах";
const RESET_TEXT = "Анхдагч загварт буцаах";
const RESET_ASK = "Одоогийн загварын текст алдагдана. Стандарт загвар руу буцаах уу?";
const RESET_OK = "Буцаах";
const UPLOAD_TEXT = "Word файл оруулах";
const UPLOADED_TEXT = "Загвар шинэчлэгдлээ.";
const RELOAD_TEXT = "Дахин ачаалах";
const BANNER_TEXT =
  "Энэ загварыг хуудсан дээр засах боломжгүй. Файлд хуудсанд харуулах боломжгүй зүйл (хүснэгт, нөхцөлт блок, зураг гэх мэт) байна. Word файлаар татаж засаад дахин оруулна уу.";
const START_HEAD = "Анхдагчаас шинээр эхлэх";
const START_DETAIL = "Одоогийн файлын текст алдагдана. Устгахаасаа өмнө файлаа татаж хадгалах боломжтой:";
const CURRENT_DOWNLOAD = "Одоогийн файлыг татах";
const START_ASK =
  "Одоогийн файлын текст алдагдана. Файлаа дээрх «Одоогийн файлыг татах» холбоосоор эхлээд татаж аваарай. Анхдагч загвар руу солих уу?";
const START_OK = "Солих";
const START_BUTTON = "Анхдагчаар солих";
const LETTERHEAD_HEAD = "Тушаалын дээд хэсэг (лого, хаяг)";
const LETTERHEAD_NOTE =
  "Бланк бүх тушаалд нэг адил гарна. Энд засахгүй: бланкны тохиргоог «Бланк засах»-аар нээнэ. Доорх зураг бол тохиргооны урьдчилсан харагдац.";
const LETTERHEAD_EDIT = "Бланк засах";
const GENERIC_TEXT = "Хүсэлт амжилтгүй боллоо. Дахин оролдоно уу.";
const NETWORK_TEXT = "Сервертэй холбогдож чадсангүй. Интернэт холболтоо шалгаад дахин оролдоно уу.";
const UNSAVED_KEY = "order-template-editor";

const LINK_CLASS = "inline-flex min-h-11 items-center text-sm text-violet-700 hover:underline";
const SECONDARY_CLASS =
  "inline-flex min-h-11 items-center rounded-lg border border-slate-300 bg-surface px-4 text-sm text-slate-800 hover:bg-slate-50 disabled:opacity-60";
const PRIMARY_CLASS =
  "inline-flex min-h-11 items-center rounded-lg bg-violet-600 px-4 text-sm text-white hover:bg-violet-700 disabled:opacity-60";
const DANGER_CLASS =
  "inline-flex min-h-11 items-center rounded-lg border border-red-300 bg-surface px-4 text-sm text-red-700 hover:bg-red-50 disabled:opacity-60";

// The letterhead as the page shows it: the company's presets and lines (already expanded by the server).
function str(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function letterheadValues(letterhead: Record<string, unknown>): CompanyValues {
  const lines = Array.isArray(letterhead.lines) ? letterhead.lines.filter((line) => typeof line === "string") : [];
  return {
    letterhead_logo_place: str(letterhead.logo_place),
    letterhead_text_align: str(letterhead.text_align),
    letterhead_logo_size: str(letterhead.logo_size),
    letterhead_rule: letterhead.rule === true,
    letterhead_lines: lines.join("\n"),
  };
}

// The messages of a failed request: the server's own form errors, or the general line (or the network line).
function failureMessages(error: unknown): string[] {
  if (error instanceof TypeError) return [NETWORK_TEXT];
  const messages = (error as Partial<ApiFailure>).formErrors ?? [];
  return messages.length > 0 ? messages : [GENERIC_TEXT];
}

export function OrderTemplateEditorPage() {
  const { pk: pkParam } = useParams();
  // The pk must be a whole number; anything else is not a template.
  const pk = Number(pkParam);
  if (!Number.isInteger(pk)) return <NotFound />;
  return <OrderTemplateSession key={pk} pk={pk} />;
}

// Loads the page; the editor below is remounted (a new key) each time the page is loaded again from the server.
function OrderTemplateSession({ pk }: { pk: number }) {
  const query = useOrderTemplatePage(pk);
  const [session, setSession] = useState(0);
  const [notice, setNotice] = useState("");
  const page = query.data;

  // A user without the right is refused on the first request, and an unknown template is not found.
  if (query.isError && page === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
    return (
      <p role="alert" className="mt-4 text-sm text-red-600">
        {LOAD_FAILED}
      </p>
    );
  }
  if (page === undefined) return <p className="mt-4 text-sm text-slate-500">{LOADING}</p>;

  // A save-free write that the server accepted (reset, upload) has already refreshed the cached page (its mutation
  // invalidates it and waits), so the editor only remounts with that copy.
  const remount = (message = "") => {
    setNotice(message);
    setSession((value) => value + 1);
  };

  // The stale reload: the page is fetched again, then the editor remounts with the server's copy. When that fetch
  // fails, nothing remounts: the draft stays and the caller shows the error.
  const refresh = async (): Promise<boolean> => {
    const result = await query.refetch();
    if (result.isError) return false;
    remount();
    return true;
  };

  return <TemplateEditor key={session} pk={pk} page={page} notice={notice} onRemount={remount} onRefresh={refresh} />;
}

function TemplateEditor({
  pk,
  page,
  notice,
  onRemount,
  onRefresh,
}: {
  pk: number;
  page: OrderTemplatePageOut;
  notice: string;
  onRemount: (message?: string) => void;
  onRefresh: () => Promise<boolean>;
}) {
  const save = useSaveOrderTemplate();
  const reset = useResetOrderTemplate();
  const upload = useUploadOrderTemplate();
  const editorRef = useRef<OrderDocEditorHandle>(null);
  // The document the editor started with (the editor reads it once, at mount).
  const [initialDoc] = useState<EditorDoc | null>(page.doc);
  // What the server stored (the baseline of the unsaved check) and what the page shows now.
  const [saved, setSaved] = useState<{ doc: EditorDoc | null; showLetterhead: boolean }>(() => ({
    doc: page.doc,
    showLetterhead: page.show_letterhead,
  }));
  const [draft, setDraft] = useState<EditorDoc | null>(page.doc);
  const [showLetterhead, setShowLetterhead] = useState(page.show_letterhead);
  const [updatedAt, setUpdatedAt] = useState(page.updated_at);
  const [errors, setErrors] = useState<string[]>([]);
  const [stale, setStale] = useState(false);
  const [status, setStatus] = useState(notice);
  const [busy, setBusy] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewKey, setPreviewKey] = useState(0);
  // A ref, not state: a second click in the same tick sends nothing.
  const inFlight = useRef(false);

  // Editable: the user may change the template and the stored file is one the editor can show.
  const editable = page.can_change && draft !== null;
  const docChanged = draft !== null && saved.doc !== null && isDirty(saved.doc, draft);
  const dirty = editable && (docChanged || showLetterhead !== saved.showLetterhead);

  // The unsaved registry (lib/unsaved.ts): the app's leave question and the browser's close guard read it.
  useUnsavedFlag(UNSAVED_KEY, dirty);
  useUnsavedGuard();

  useEffect(() => {
    const previous = document.title;
    document.title = page.label + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, [page.label]);

  const clearMessages = () => {
    setErrors([]);
    setStale(false);
  };

  // The reload button: when the server copy cannot be fetched, the draft stays and the error line is added.
  const reload = async () => {
    const loaded = await onRefresh();
    if (!loaded) setErrors((previous) => [...previous, GENERIC_TEXT]);
  };

  // Save: one request with the stored token, the document and the switch. A stale answer keeps the draft and offers
  // the reload; a refused answer lists its messages and keeps the draft as well.
  const submit = async () => {
    if (inFlight.current || !editable || draft === null) return;
    inFlight.current = true;
    setBusy(true);
    clearMessages();
    setStatus(SAVING_TEXT);
    const sent = draft;
    const sentShow = showLetterhead;
    try {
      const result = await save.mutateAsync({ pk, updatedAt, doc: sent, showLetterhead: sentShow });
      if (result.ok) {
        setUpdatedAt(result.updated_at ?? updatedAt);
        setSaved({ doc: sent, showLetterhead: sentShow });
        setStatus(SAVED_TEXT);
      } else {
        setErrors(result.errors.length > 0 ? result.errors : [GENERIC_TEXT]);
        setStale(result.stale);
        setStatus("");
      }
    } catch (error) {
      setErrors(failureMessages(error));
      setStatus("");
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };

  // Reset (and the read-only «Анхдагчаар солих», which is the same call): the starter file goes in, then the page loads
  // the server's copy.
  const runReset = async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    clearMessages();
    setStatus(LOADING);
    try {
      const result = await reset.mutateAsync(pk);
      if (result.ok) {
        onRemount();
        return;
      }
      setErrors(result.errors.length > 0 ? result.errors : [GENERIC_TEXT]);
      setStatus("");
    } catch (error) {
      setErrors(failureMessages(error));
      setStatus("");
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };

  const askReset = async () => {
    if (await confirm(RESET_ASK, { ok: RESET_OK })) await runReset();
  };

  const askStart = async () => {
    if (await confirm(START_ASK, { ok: START_OK })) await runReset();
  };

  // Upload: a chosen .docx replaces the file. An unsaved edit asks first (the reload drops it). A refused file lists the
  // server's problems and writes nothing.
  const pickFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null;
    event.target.value = "";
    if (file === null || inFlight.current) return;
    if (dirty && !(await confirm(LEAVE_MESSAGE, { ok: LEAVE_OK }))) return;
    inFlight.current = true;
    setBusy(true);
    clearMessages();
    setStatus(LOADING);
    try {
      const result = await upload.mutateAsync({ pk, file, showLetterhead });
      if (result.ok) {
        onRemount(UPLOADED_TEXT);
        return;
      }
      setErrors(result.errors.length > 0 ? result.errors : [GENERIC_TEXT]);
      setStatus("");
    } catch (error) {
      setErrors(failureMessages(error));
      setStatus("");
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };

  const openPreview = () => {
    setPreviewOpen(true);
    setPreviewKey((value) => value + 1);
  };

  const pick = (name: string) => editorRef.current?.insertField(name);

  const canReset = page.can_change && !page.uses_starter;
  const downloadCurrent = downloadUrl(pk, "current");

  return (
    <>
      <AppLink to={LIST_PATH} className={LINK_CLASS}>
        {BACK_TEXT}
      </AppLink>

      <header className="mt-2 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold">{page.label}</h1>
        <div className="flex flex-wrap items-center gap-2">
          {editable ? (
            <Checkbox
              id="order-template-show-letterhead"
              checked={showLetterhead}
              disabled={busy}
              label={SWITCH_TEXT}
              onChange={setShowLetterhead}
            />
          ) : null}
          <button type="button" onClick={openPreview} className={SECONDARY_CLASS}>
            {PREVIEW_TEXT}
          </button>
          {editable ? (
            <button type="button" disabled={busy} onClick={() => void submit()} className={PRIMARY_CLASS}>
              {SAVE_TEXT}
            </button>
          ) : null}
          <a href={downloadCurrent} className={SECONDARY_CLASS}>
            {DOWNLOAD_TEXT}
          </a>
          {canReset ? (
            <button type="button" disabled={busy} onClick={() => void askReset()} className={SECONDARY_CLASS}>
              {RESET_TEXT}
            </button>
          ) : null}
          {page.can_change ? (
            <label className={`${SECONDARY_CLASS} cursor-pointer focus-within:ring-2 focus-within:ring-violet-600`}>
              {UPLOAD_TEXT}
              <input
                type="file"
                accept=".docx"
                disabled={busy}
                className="sr-only"
                onChange={(event) => void pickFile(event)}
              />
            </label>
          ) : null}
        </div>
      </header>

      {errors.length > 0 ? (
        <div role="alert" className="mt-3 space-y-1 rounded bg-red-50 p-2 text-sm text-red-700">
          {errors.map((message, index) => (
            <p key={index}>{message}</p>
          ))}
          {stale ? (
            <button type="button" onClick={() => void reload()} className={`${SECONDARY_CLASS} mt-1`}>
              {RELOAD_TEXT}
            </button>
          ) : null}
        </div>
      ) : null}
      <p role="status" className="mt-2 text-sm text-emerald-700">
        {status}
      </p>

      {editable ? null : (
        <div role="note" className="mt-3 space-y-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-slate-800">
          <p>{BANNER_TEXT}</p>
          {page.can_change && !page.uses_starter ? (
            <details>
              <summary className="inline-flex min-h-11 cursor-pointer items-center">{START_HEAD}</summary>
              <div className="space-y-2 pt-1">
                <p>
                  {START_DETAIL}{" "}
                  <a href={downloadCurrent} className={LINK_CLASS}>
                    {CURRENT_DOWNLOAD}
                  </a>
                </p>
                <button type="button" disabled={busy} onClick={() => void askStart()} className={DANGER_CLASS}>
                  {START_BUTTON}
                </button>
              </div>
            </details>
          ) : null}
        </div>
      )}

      <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <div className="min-w-0 space-y-4">
          <section aria-label="Бланк" className="rounded-xl border border-slate-200 bg-surface p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold">{LETTERHEAD_HEAD}</h2>
              <AppLink to={COMPANY_PATH} className={LINK_CLASS}>
                {LETTERHEAD_EDIT}
              </AppLink>
            </div>
            <p className="text-sm text-slate-600">{LETTERHEAD_NOTE}</p>
            <div className={`mt-2 ${showLetterhead ? "" : "opacity-50"}`}>
              <LetterheadMock values={letterheadValues(page.letterhead)} companyName="" directorName="" />
            </div>
          </section>

          <OrderDocEditor
            ref={editorRef}
            doc={initialDoc}
            fields={page.fields}
            canChange={page.can_change}
            onChange={setDraft}
          />

          {previewOpen ? (
            <PreviewPanel
              key={previewKey}
              pk={pk}
              doc={draft}
              showLetterhead={showLetterhead}
              employeeChoices={page.employee_choices}
              onClose={() => setPreviewOpen(false)}
            />
          ) : null}
        </div>

        <FieldPanel
          groups={page.panel_groups}
          otherFields={page.other_fields}
          disabled={!editable}
          onPick={pick}
        />
      </div>
    </>
  );
}
