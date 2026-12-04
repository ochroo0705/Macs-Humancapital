import { useEffect, useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router";
import { downloadTemplate, useRecentImports, useUploadImport, type ImportFailure } from "../../api/staffImport";
import { AppLink } from "../../lib/AppLink";
import { useTransitionNavigate } from "../../lib/viewTransition";
import { Forbidden } from "../../routes/ErrorPage";
import { ScrollHost } from "../../widgets/Scrollbar";
import { ImportSteps } from "./ImportSteps";

// Port of app/employees/templates/employees/import_upload.html at /employees/import/: step 1 of the staff import. Texts and
// classes are copied from the template. The server checks the file again and stays authoritative; the .xlsx check here
// only saves a round trip, with the same line as Django.
const TITLE = "Ажилтан импортлох";
const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const FILE_REQUIRED = "Файлаа сонгоно уу.";
const FILE_TYPE = "Зөвхөн .xlsx файл оруулна уу.";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const FILE_BOX =
  "cursor-pointer rounded-lg border border-slate-300 px-4 py-2 text-sm hover:bg-slate-50 focus-within:outline focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-violet-500";

// A step that finds its file unreadable navigates here with { replace: true, state: { notice } }; Django shows the same line.
function noticeFrom(state: unknown): string {
  const notice = (state as { notice?: unknown } | null)?.notice;
  return typeof notice === "string" ? notice : "";
}

export function UploadPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const goTo = useTransitionNavigate();
  const [notice] = useState(() => noticeFrom(location.state));
  // The line is read once: the state is cleared from this history entry, so a reload or Back does not repeat it.
  useEffect(() => {
    if (noticeFrom(location.state) !== "") navigate(location.pathname, { replace: true, state: null });
  }, [location.state, location.pathname, navigate]);
  const recent = useRecentImports();
  const upload = useUploadImport();
  const [file, setFile] = useState<File | null>(null);
  const [fileLine, setFileLine] = useState("");
  const [formLine, setFormLine] = useState("");

  // base.html builds the title as "<block> · MACS Human Capital".
  useEffect(() => {
    const previous = document.title;
    document.title = TITLE + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, []);

  const recentFailure = recent.error as ImportFailure | null;
  const uploadFailure = upload.error as ImportFailure | null;
  // A user without the right is refused on the first request: the forbidden screen, as the other pages.
  if (recentFailure?.status === 403 || uploadFailure?.status === 403) return <Forbidden />;

  function onFileChange(event: { target: { files: FileList | null } }) {
    setFile(event.target.files?.[0] ?? null);
    setFileLine("");
    setFormLine("");
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormLine("");
    if (file === null) {
      setFileLine(FILE_REQUIRED);
      return;
    }
    if (!file.name.toLowerCase().endsWith(".xlsx")) {
      setFileLine(FILE_TYPE);
      return;
    }
    setFileLine("");
    upload.mutate(
      { file },
      {
        // Only a stored workbook leaves this page; a refusal keeps the page and its typed file.
        onSuccess: (answer) => navigate(`/employees/import/${encodeURIComponent(answer.id)}/map/`),
        onError: (error) => {
          const failure = error as ImportFailure;
          const line = failure.fieldErrors?.file?.[0];
          if (line) setFileLine(line);
          else setFormLine(failure.formErrors?.[0] ?? LOAD_FAILED);
        },
      },
    );
  }

  function onTemplate() {
    downloadTemplate().catch(() => setFormLine(LOAD_FAILED));
  }

  const rows = recent.data?.recent ?? [];

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-2">
        <h1 className="text-xl font-semibold">{TITLE}</h1>
        <div className="ml-auto flex flex-wrap items-center justify-end gap-x-3 gap-y-2">
          <button
            type="button"
            onClick={onTemplate}
            className="rounded-lg border border-slate-300 px-4 py-2 text-sm hover:bg-slate-50"
          >
            Загвар татах
          </button>
          <AppLink to="/employees/" className="text-sm text-violet-700 hover:underline">
            Ажилтнууд руу буцах
          </AppLink>
        </div>
      </div>
      <ImportSteps step={1} />
      {notice ? <p className="mb-4 rounded bg-red-50 p-2 text-sm text-red-700">{notice}</p> : null}

      <div className="max-w-2xl rounded-xl border border-slate-200 bg-surface p-6">
        <p className="text-sm text-slate-600">
          Excel файлаас ажилтнуудыг нэг дор оруулна. Эхлээд загварыг татаж, мөр бүрт нэг ажилтныг бөглөнө үү. Загварын
          «Жишээ» мөрийг импортлох үед алгасна.
        </p>
        <form onSubmit={onSubmit} noValidate className="mt-4 space-y-4">
          {formLine ? <p className="rounded bg-red-50 p-2 text-sm text-red-700">{formLine}</p> : null}
          <div>
            <span id="staff-import-file-label" className="mb-1 block text-sm font-medium">
              Excel файл (.xlsx) *
            </span>
            <label className={FILE_BOX}>
              Файл сонгох
              <input
                type="file"
                name="file"
                accept=".xlsx"
                aria-labelledby="staff-import-file-label"
                aria-invalid={fileLine !== "" || undefined}
                className="sr-only"
                onChange={onFileChange}
              />
            </label>
            <span data-file-name="" className="ml-2 text-xs text-slate-500">
              {file?.name ?? ""}
            </span>
            {fileLine ? <p className="mt-1 text-xs text-red-600">{fileLine}</p> : null}
          </div>
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={upload.isPending}
              className="rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Үргэлжлүүлэх
            </button>
          </div>
        </form>
      </div>

      <h2 className="sec-title mt-8">Сүүлд импортолсон</h2>
      {recent.isError ? (
        <p role="alert" className="mt-3 text-sm text-red-600">
          {LOAD_FAILED}
        </p>
      ) : recent.data ? (
        <ScrollHost fit className="ptable ptable-fit">
          <table>
            <thead>
              <tr className="text-left text-slate-500">
                <th>Файл</th>
                <th>Огноо</th>
                <th className="text-right">Нэмсэн</th>
                <th className="pl-6 text-right">Давхардсан</th>
                <th className="pl-6 text-right">Алдаатай</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const path = `/employees/import/${encodeURIComponent(row.id)}/result/`;
                return (
                  <tr key={row.id} className="hover:bg-violet-50 cursor-pointer" onClick={() => goTo(path)}>
                    <td>{row.filename}</td>
                    <td>{row.finished_on ?? ""}</td>
                    <td className="text-right">{row.created}</td>
                    <td className="pl-6 text-right">{row.duplicates}</td>
                    <td className="pl-6 text-right">{row.rejected}</td>
                    <td className="text-right">
                      <AppLink
                        to={path}
                        onClick={(event) => event.stopPropagation()}
                        className="text-violet-700 hover:underline"
                      >
                        Дэлгэрэнгүй
                      </AppLink>
                    </td>
                  </tr>
                );
              })}
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-6 text-center text-slate-500">
                    Импортолсон файл алга.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </ScrollHost>
      ) : null}
    </>
  );
}
