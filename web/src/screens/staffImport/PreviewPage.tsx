import { useEffect, useRef, useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router";
import {
  useImportPreview,
  useRunImport,
  wrongStepOf,
  type ImportFailure,
  type StaffImportPreviewOut,
} from "../../api/staffImport";
import { AppLink } from "../../lib/AppLink";
import { Forbidden, NotFound } from "../../routes/ErrorPage";
import { ScrollHost } from "../../widgets/Scrollbar";
import { ImportSteps } from "./ImportSteps";
import { LOAD_FAILED, refusalLine, sendsAway, UPLOAD_PATH, useUnreadableBack } from "./importErrors";
import { useWrongStep } from "./useWrongStep";

// Port of app/employees/templates/employees/import_preview.html at /employees/import/<id>/preview/: step 3 of the staff
// import. Texts and classes are copied from the template. The run goes through the server's rules: a refusal is data
// (ok false with the line) and nothing is written then.
const TITLE = "Урьдчилан харах";
const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const EDIT_LINK = "Баганыг засах";
const UPLOAD_LINK = "Файл оруулах хуудас руу";
const ERRORS_LINE =
  "Шинээр нэмэх ажилтан алга. Энэ товч ямар ч ажилтан нэмэхгүй. Алдаатай мөрүүдийг татах хуудас руу шилжинэ.";
const ERRORS_BUTTON = "Алдаатай мөрүүдийг татаж авах";
const EMPTY_BUTTON = "Импортлох";
const EMPTY_LINE = "Файлд ажилтны мөр алга. Файлаа засаад дахин оруулна уу.";
const NO_ROWS = "Мөр олдсонгүй.";
const IGNORED_PREFIX = "Цалин, даатгалтай холбоотой багана (";
const IGNORED_SUFFIX = ") таны эрхээр импортлогдохгүй. Алгасагдана.";
const RESULT_PATH = (id: string) => `/employees/import/${encodeURIComponent(id)}/result/`;
const MAP_PATH = (id: string) => `/employees/import/${encodeURIComponent(id)}/map/`;
const PRIMARY = "rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700";
const SECONDARY = "rounded-lg border border-slate-300 px-4 py-2 text-sm";
const NOTICE = "mb-4 rounded bg-red-50 p-2 text-sm text-red-700";
const CARD = "card-soft rounded-xl bg-surface p-4";
const STATUS_LOOK: Record<string, string> = {
  new: "bg-emerald-100 text-emerald-800",
  duplicate: "bg-amber-100 text-amber-900",
  error: "bg-red-50 text-red-700 ring-1 ring-inset ring-red-200",
};

function confirmLabel(count: number): string {
  return `Импорт хийх ${count} ажилтны тоог бичнэ үү *`;
}

function importButton(count: number): string {
  return `${count} ажилтныг импортлох`;
}

// A typed count is a whole number of at least 1.
function isCount(text: string): boolean {
  return /^\d+$/.test(text) && Number(text) >= 1;
}

export function PreviewPage() {
  const { id = "" } = useParams();
  const preview = useImportPreview(id);
  useWrongStep(preview.error, id);
  useUnreadableBack(preview.error);

  // base.html builds the title as "<block> · MACS Human Capital".
  useEffect(() => {
    const previous = document.title;
    document.title = TITLE + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, []);

  const failure = preview.error as ImportFailure | null;
  if (failure?.status === 403) return <Forbidden />;
  if (failure?.status === 404) return <NotFound />;

  // The edit link shows only for a draft that is not running (Django hides it on the busy line).
  const editLink = preview.data && !preview.data.busy;

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-2">
        <h1 className="text-xl font-semibold">{TITLE}</h1>
        {editLink ? (
          <div className="ml-auto flex flex-wrap items-center justify-end gap-x-3 gap-y-2">
            <AppLink to={MAP_PATH(id)} className="text-sm text-violet-700 hover:underline">
              {EDIT_LINK}
            </AppLink>
          </div>
        ) : null}
      </div>
      <ImportSteps step={3} />

      {preview.data ? (
        preview.data.busy ? (
          <BusyLine page={preview.data} />
        ) : (
          <ReadyPreview id={id} page={preview.data} />
        )
      ) : preview.isError && !sendsAway(preview.error) ? (
        <p role="alert" className="mt-3 text-sm text-red-600">
          {LOAD_FAILED}
        </p>
      ) : null}
    </>
  );
}

// A running draft: the amber line, and the upload link when the run is dead (no counts are sent).
function BusyLine({ page }: { page: StaffImportPreviewOut }) {
  return (
    <>
      <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-800">{page.busy}</p>
      {page.busy_link ? (
        <p className="mt-4">
          <AppLink to={UPLOAD_PATH} className="text-violet-700 hover:underline">
            {UPLOAD_LINK}
          </AppLink>
        </p>
      ) : null}
    </>
  );
}

function ReadyPreview({ id, page }: { id: string; page: StaffImportPreviewOut }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const run = useRunImport(id);
  const [typed, setTyped] = useState("");
  const [refusal, setRefusal] = useState("");
  // Set while a run is open: a second click (before the disabled state paints) sends nothing.
  const sending = useRef(false);
  // A run that finds the draft running (started in another tab) answers wrong_step "preview", the step this page is on.
  // React Router does not refetch on a navigation to the same address, so the preview is read again here and the busy
  // line comes back; useWrongStep is not used for this step.
  const runWrongStep = wrongStepOf(run.error);
  useEffect(() => {
    if (runWrongStep === "preview") void queryClient.invalidateQueries({ queryKey: ["staff-import", id, "preview"] });
  }, [run.error, runWrongStep, id, queryClient]);
  useWrongStep(runWrongStep === "preview" ? null : run.error, id);
  useUnreadableBack(run.error);

  const typedOk = isCount(typed.trim());
  const canRun = !page.needs_confirm || typedOk;
  // A refused run keeps the line from the server; a refused request shows its Mongolian line.
  const line = refusal || (run.error && !sendsAway(run.error) ? refusalLine(run.error) : "");

  function start() {
    if (sending.current) return;
    if (page.needs_confirm && !typedOk) return;
    sending.current = true;
    setRefusal("");
    run.mutate(
      { confirm_count: page.needs_confirm ? typed.trim() : "" },
      {
        onSuccess: (answer) => {
          if (answer.ok) {
            navigate(RESULT_PATH(id));
            return;
          }
          // The server may now count differently (more new people, another tab imported): read the preview again so
          // the count box and the counts match it. The refusal line is kept in local state across that refetch.
          setRefusal(answer.detail ?? "");
          void queryClient.invalidateQueries({ queryKey: ["staff-import", id, "preview"] });
        },
        onSettled: () => {
          sending.current = false;
        },
      },
    );
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    start();
  }

  return (
    <>
      <p className="mb-4 text-sm text-slate-600">{`Файл: ${page.filename}`}</p>
      {line ? <p className={NOTICE}>{line}</p> : null}

      <div className="grid gap-3 sm:grid-cols-3">
        <div className={CARD}>
          <p className="text-sm text-slate-500">Шинээр нэмэх</p>
          <p className="text-2xl font-semibold">{page.new}</p>
        </div>
        <div className={CARD}>
          <p className="text-sm text-slate-500">Давхардсан</p>
          <p className="text-2xl font-semibold">{page.duplicates}</p>
        </div>
        <div className={CARD}>
          <p className="text-sm text-slate-500">Алдаатай</p>
          <p className="text-2xl font-semibold">{page.errors}</p>
        </div>
      </div>

      {page.new_departments.length > 0 || page.new_positions.length > 0 ? (
        <div className="mt-4 rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
          {page.new_departments.length > 0 ? (
            <p>{`Шинээр үүсэх хэлтэс: ${page.new_departments.join(", ")}`}</p>
          ) : null}
          {page.new_positions.length > 0 ? (
            <p>{`Шинээр үүсэх албан тушаал: ${page.new_positions.join(", ")}`}</p>
          ) : null}
        </div>
      ) : null}

      {page.lists.length > 0 ? (
        <div className="mt-4 rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
          <p className="mb-1 font-medium">Нэмэлт жагсаалтын хуудас</p>
          <ul className="space-y-1">
            {page.lists.map((sheet, index) => (
              <li key={`${index}-${sheet.title}`}>
                {`${sheet.title}: ${sheet.total} мөр, нэмэгдэх ${sheet.ok}`}
                {sheet.refused ? (
                  <>
                    {", "}
                    <span className="text-amber-700">{`алгасагдах ${sheet.refused}`}</span>
                  </>
                ) : null}
                {sheet.notes.length > 0 ? (
                  <ul className="ml-4 list-disc text-xs text-slate-500">
                    {sheet.notes.map((note, noteIndex) => (
                      <li key={noteIndex}>{note}</li>
                    ))}
                  </ul>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {page.ignored.length > 0 ? (
        <p className="mt-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-800">
          {`${IGNORED_PREFIX}${page.ignored.join(", ")}${IGNORED_SUFFIX}`}
        </p>
      ) : null}

      <form onSubmit={onSubmit} noValidate className="mt-6 flex flex-wrap items-end justify-end gap-3">
        {page.needs_confirm ? (
          <label className="block w-full text-sm sm:w-auto">
            <span className="mb-1 block">{confirmLabel(page.new)}</span>
            <input
              type="number"
              name="confirm_count"
              min={1}
              required
              value={typed}
              onChange={(event) => setTyped(event.target.value)}
              className="w-40 rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
        ) : null}
        {page.new > 0 ? (
          <button
            type="submit"
            disabled={run.isPending || !canRun}
            className={`${PRIMARY} disabled:cursor-not-allowed disabled:opacity-50`}
          >
            {importButton(page.new)}
          </button>
        ) : page.errors > 0 ? (
          <>
            <p className="w-full text-right text-sm text-slate-500">{ERRORS_LINE}</p>
            <button type="submit" disabled={run.isPending} className={`${SECONDARY} disabled:opacity-50`}>
              {ERRORS_BUTTON}
            </button>
          </>
        ) : (
          <>
            <button type="button" disabled className={`${PRIMARY} cursor-not-allowed opacity-50`}>
              {EMPTY_BUTTON}
            </button>
            <p className="w-full text-right text-sm text-slate-500">{EMPTY_LINE}</p>
          </>
        )}
      </form>

      <h2 className="sec-title mt-8">Мөрүүд</h2>
      {page.total_rows > 100 ? (
        <p className="mb-2 text-xs text-slate-500">{`Эхний 100 мөрийг харуулж байна. Нийт ${page.total_rows} мөр.`}</p>
      ) : null}
      <ScrollHost fit className="ptable ptable-fit">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-slate-500">
              <th>Мөр</th>
              <th>Нэр</th>
              <th>Регистр, паспорт</th>
              <th>Хэлтэс</th>
              <th>Албан тушаал</th>
              <th>Төлөв</th>
              <th>Тэмдэглэл</th>
            </tr>
          </thead>
          <tbody>
            {page.rows.map((row) => (
              <tr key={row.number}>
                <td>{row.number}</td>
                <td>{row.name}</td>
                <td>{row.identity}</td>
                <td>{row.department}</td>
                <td>{row.position}</td>
                <td>
                  <span className={`rounded-full px-2 py-0.5 text-xs ${STATUS_LOOK[row.status] ?? ""}`}>
                    {row.status_label}
                  </span>
                </td>
                <td className="text-slate-600">{row.note}</td>
              </tr>
            ))}
            {/* UI_RULES §1: an empty list row uses text-slate-500, not slate-400 (contrast on white). */}
            {page.rows.length === 0 ? (
              <tr>
                <td colSpan={7} className="py-6 text-center text-slate-500">
                  {NO_ROWS}
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </ScrollHost>
    </>
  );
}
