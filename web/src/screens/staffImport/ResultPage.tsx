import { useEffect, useState } from "react";
import { useParams } from "react-router";
import {
  downloadRejected,
  useImportResult,
  type ImportFailure,
  type StaffImportResultOut,
} from "../../api/staffImport";
import { AppLink } from "../../lib/AppLink";
import { Forbidden, NotFound } from "../../routes/ErrorPage";
import { ImportSteps } from "./ImportSteps";
import { LOAD_FAILED, refusalLine, sendsAway, UPLOAD_PATH, useUnreadableBack } from "./importErrors";
import { useWrongStep } from "./useWrongStep";

// Port of app/employees/templates/employees/import_result.html at /employees/import/<id>/result/: step 4 of the staff
// import. Texts and classes are copied from the template. The rejected rows are downloaded through downloadRejected.
const TITLE = "Импортын үр дүн";
const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const PEOPLE_LIST_PATH = "/employees/";
const PRIMARY = "rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700";
const SECONDARY = "rounded-lg border border-slate-300 px-4 py-2 text-sm";
const CARD = "card-soft rounded-xl bg-surface p-4";
const BLOCK = "mt-6 rounded-xl border border-slate-200 bg-surface p-4";
const DOWNLOAD_BUTTON = "mt-3 inline-block rounded-lg border border-slate-300 px-4 py-2 text-sm";

export function ResultPage() {
  const { id = "" } = useParams();
  const result = useImportResult(id);
  useWrongStep(result.error, id);
  useUnreadableBack(result.error);

  // base.html builds the title as "<block> · MACS Human Capital".
  useEffect(() => {
    const previous = document.title;
    document.title = TITLE + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, []);

  const failure = result.error as ImportFailure | null;
  if (failure?.status === 403) return <Forbidden />;
  if (failure?.status === 404) return <NotFound />;

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-2">
        <h1 className="text-xl font-semibold">{TITLE}</h1>
      </div>
      <ImportSteps step={4} />

      {result.data ? (
        <ResultBody id={id} page={result.data} />
      ) : result.isError && !sendsAway(result.error) ? (
        <p role="alert" className="mt-3 text-sm text-red-600">
          {LOAD_FAILED}
        </p>
      ) : null}
    </>
  );
}

function ResultBody({ id, page }: { id: string; page: StaffImportResultOut }) {
  const [downloadLine, setDownloadLine] = useState("");
  const refusedNote =
    page.list_refused > 0
      ? ` Жагсаалтын хуудасны ${page.list_refused} нэмэгдээгүй мөр мөн файлд байна: тэдгээрийг ажилтны «Хувийн мэдээлэл» хэсэгт гараар нэмнэ үү.`
      : "";

  function download() {
    setDownloadLine("");
    downloadRejected(id).catch((error: unknown) => setDownloadLine(refusalLine(error)));
  }

  return (
    <>
      <p className="mb-4 text-sm text-slate-600">
        {`Файл: ${page.filename}${page.finished_on ? ` · Импорт хийсэн: ${page.finished_on}` : ""}`}
      </p>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className={CARD}>
          <p className="text-sm text-slate-500">Нэмэгдсэн</p>
          <p className="text-2xl font-semibold">{page.created}</p>
        </div>
        <div className={CARD}>
          <p className="text-sm text-slate-500">Давхардсан</p>
          <p className="text-2xl font-semibold">{page.duplicates}</p>
        </div>
        <div className={CARD}>
          <p className="text-sm text-slate-500">Алдаатай</p>
          <p className="text-2xl font-semibold">{page.rejected}</p>
        </div>
      </div>

      {page.list_results.length > 0 ? (
        <div className={BLOCK}>
          <p className="mb-2 text-sm font-medium">Нэмэлт жагсаалтын хуудас</p>
          <table className="text-sm">
            <thead>
              <tr className="text-left text-slate-500">
                <th className="pr-6">Жагсаалт</th>
                <th className="pr-6 text-right">Нэмэгдсэн</th>
                <th className="text-right">Нэмэгдээгүй</th>
              </tr>
            </thead>
            <tbody>
              {page.list_results.map((item, index) => (
                <tr key={`${index}-${item.title}`}>
                  <td className="pr-6">{item.title}</td>
                  <td className="pr-6 text-right">{item.added}</td>
                  <td className="text-right">{item.refused}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {page.can_download_rejected && page.rejected > 0 ? (
        <div className={BLOCK}>
          <p className="text-sm text-slate-700">
            {`Алдаатай ${page.rejected} мөрийг Excel файлаар татаж, засаад дахин оруулна уу. Файлд мөр бүрийн алдаа «Алдаа» баганад бичигдсэн байна.${refusedNote}`}
          </p>
          <button type="button" onClick={download} className={DOWNLOAD_BUTTON}>
            Алдаатай мөрийг татах
          </button>
        </div>
      ) : page.can_download_rejected ? (
        <div className={BLOCK}>
          <p className="text-sm text-slate-700">
            {`Жагсаалтын хуудасны ${page.list_refused} мөр нэмэгдсэнгүй. Тэдгээрийг Excel файлаар татаж, алдааг нь «Алдаа» баганаас уншаад ажилтны «Хувийн мэдээлэл» хэсэгт гараар нэмнэ үү.`}
          </p>
          <button type="button" onClick={download} className={DOWNLOAD_BUTTON}>
            Нэмэгдээгүй мөрийг татах
          </button>
        </div>
      ) : null}
      {downloadLine ? (
        <p role="alert" className="mt-3 text-sm text-red-600">
          {downloadLine}
        </p>
      ) : null}

      <div className="mt-6 flex flex-wrap items-center gap-3">
        <AppLink to={PEOPLE_LIST_PATH} className={PRIMARY}>
          Ажилтнуудын жагсаалт
        </AppLink>
        <AppLink to={UPLOAD_PATH} className={SECONDARY}>
          Өөр файл импортлох
        </AppLink>
      </div>
    </>
  );
}
