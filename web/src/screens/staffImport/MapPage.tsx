import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router";
import {
  useImportMap,
  useRereadMap,
  useSaveMap,
  type ImportFailure,
  type StaffImportMapOut,
} from "../../api/staffImport";
import { AppLink } from "../../lib/AppLink";
import { Forbidden, NotFound } from "../../routes/ErrorPage";
import { DatePicker } from "../../widgets/DatePicker";
import { Select, type SelectOption } from "../../widgets/Select";
import { LOAD_FAILED, refusalLine, sendsAway, UPLOAD_PATH, useUnreadableBack } from "./importErrors";
import { applyGuesses, initialState, setColumn, toSavePayload, type MapState } from "./mapState";
import { ImportSteps } from "./ImportSteps";
import { useAiSuggestions } from "./useAiSuggestions";
import { useWrongStep } from "./useWrongStep";

// Port of app/employees/templates/employees/import_map.html at /employees/import/<id>/map/: step 2 of the staff import.
// Texts and classes are copied from the template (the empty-list line uses slate-500, docs/UI_RULES.md §1). The AI's
// guesses are asked once after the page shows (import_map.js): they fill only the selects still empty.
const TITLE = "Баганы холбоо";
const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const INTRO =
  "Файлын толгой мөр бүрийг ажилтны талбартай холбоно уу. «— алгасах —» гэж сонгосон багана импортлогдохгүй.";
const IGNORED_PREFIX = "Цалин, даатгалтай холбоотой багана (";
const IGNORED_SUFFIX = ") таны эрхээр импортлогдохгүй. Алгасагдана.";
const MISSING_TEXT = "Дараах заавал талбарт багана холбох эсвэл утга өгөх шаардлагатай:";
const AI_WAITING = "AI үлдсэн баганыг тааруулж байна… Хүлээх шаардлагагүй, гараар холбож болно.";
const AI_FAILED = "AI санал өгч чадсангүй. Үлдсэн баганыг гараар холбоно уу.";
const AI_NONE = "AI нэмж тааруулах багана олсонгүй.";
const AI_TITLE = "AI санал болгосон — шалгана уу";
const SKIP_LABEL = "— алгасах —";
const INPUT = "w-full rounded-lg border border-slate-300 px-3 py-2 text-sm";
const SECONDARY = "rounded-lg border border-slate-300 px-4 py-2 text-sm";
const PRIMARY = "rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700";
const ERROR_LINE = "mb-4 rounded bg-red-50 p-2 text-sm text-red-700";
const AI_BOX = "mb-3 flex items-center gap-2 rounded-lg px-3 py-2 text-sm";
const AI_DONE_BOX = `${AI_BOX} bg-violet-50 text-violet-900`;
const AI_FAILED_BOX = `${AI_BOX} bg-amber-50 text-amber-800`;
const BADGE =
  "shrink-0 rounded-full bg-violet-100 px-2 py-0.5 text-xs font-medium text-violet-900 ring-1 ring-inset ring-violet-300";

// The sentinel for a failed AI answer (the answer carries no suggestions to compare by identity).
const FAILED_GUESSES: Record<string, string> = {};

type Notice = { errors: string[]; missing: string[] };
type AiLine = { status: "done" | "failed"; count: number };

export function MapPage() {
  const { id = "" } = useParams();
  const map = useImportMap(id);
  // Each successful reread raises this; the form below is then rebuilt from the reloaded map, with a fresh AI request.
  const [generation, setGeneration] = useState(0);
  useWrongStep(map.error, id);
  useUnreadableBack(map.error);

  // base.html builds the title as "<block> · MACS Human Capital".
  useEffect(() => {
    const previous = document.title;
    document.title = TITLE + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, []);

  const failure = map.error as ImportFailure | null;
  if (failure?.status === 403) return <Forbidden />;
  if (failure?.status === 404) return <NotFound />;

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-2">
        <h1 className="text-xl font-semibold">{TITLE}</h1>
        <div className="ml-auto flex flex-wrap items-center justify-end gap-x-3 gap-y-2">
          <AppLink to={UPLOAD_PATH} className="text-sm text-violet-700 hover:underline">
            Өөр файл оруулах
          </AppLink>
        </div>
      </div>
      <ImportSteps step={2} />

      <p className="mb-4 text-sm text-slate-600">{INTRO}</p>
      {map.data ? (
        <MapForm
          key={generation}
          id={id}
          map={map.data}
          onReloaded={() => setGeneration((value) => value + 1)}
        />
      ) : map.isError && !sendsAway(map.error) ? (
        <p role="alert" className="mt-3 text-sm text-red-600">
          {LOAD_FAILED}
        </p>
      ) : null}
    </>
  );
}

function MapForm({ id, map, onReloaded }: { id: string; map: StaffImportMapOut; onReloaded: () => void }) {
  const navigate = useNavigate();
  const save = useSaveMap(id);
  const reread = useRereadMap(id);
  const ai = useAiSuggestions(id, map.ai_pending);

  const [state, setState] = useState<MapState>(() => initialState(map));
  // The latest state for the handlers and the AI effect: every change goes through commit, so a late answer fills
  // the selects as they are now, not as they were when the page rendered.
  const latest = useRef<MapState>(state);
  const [notice, setNotice] = useState<Notice>({ errors: [], missing: [] });
  const [sheet, setSheet] = useState(map.sheet);
  const [headerRows, setHeaderRows] = useState(String(map.header_rows));
  const [aiLine, setAiLine] = useState<AiLine | null>(null);
  const appliedFor = useRef<unknown>(null);
  const inFlight = useRef(false);

  useWrongStep(save.error, id);
  useWrongStep(reread.error, id);
  useUnreadableBack(save.error);
  useUnreadableBack(reread.error);

  const commit = (next: MapState) => {
    latest.current = next;
    setState(next);
  };

  // The AI answer is applied once, when it settles. A reread mounts a new form, so an old answer never reaches it.
  const settled = ai.status === "done" ? ai.guesses : ai.status === "failed" ? FAILED_GUESSES : null;
  useEffect(() => {
    if (settled === null || appliedFor.current === settled) return;
    appliedFor.current = settled;
    if (settled === FAILED_GUESSES) {
      setAiLine({ status: "failed", count: 0 });
      return;
    }
    const result = applyGuesses(latest.current, settled, map.fields);
    latest.current = result.state;
    setState(result.state);
    setAiLine({ status: "done", count: result.count });
  }, [settled, map.fields]);

  const setDefault = (key: string, value: string) =>
    commit({ ...latest.current, defaults: { ...latest.current.defaults, [key]: value } });

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      const result = await save.mutateAsync(toSavePayload(latest.current));
      if (result.ok) {
        navigate(`/employees/import/${encodeURIComponent(id)}/preview/`);
        return;
      }
      setNotice({ errors: result.errors, missing: result.missing });
    } catch (error) {
      if (!sendsAway(error)) setNotice({ errors: [refusalLine(error)], missing: [] });
    } finally {
      inFlight.current = false;
    }
  }

  async function onReread(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      const result = await reread.mutateAsync({ sheet, header_rows: Number(headerRows) });
      if (result.ok) {
        onReloaded();
        return;
      }
      setNotice({ errors: result.errors, missing: [] });
    } catch (error) {
      if (!sendsAway(error)) setNotice({ errors: [refusalLine(error)], missing: [] });
    } finally {
      inFlight.current = false;
    }
  }

  const columnOptions: SelectOption[] = [
    { value: "", label: SKIP_LABEL },
    ...map.fields.map((field) => ({ value: field.key, label: field.label })),
  ];
  const aiText =
    aiLine === null
      ? AI_WAITING
      : aiLine.status === "failed"
        ? AI_FAILED
        : aiLine.count > 0
          ? `AI ${aiLine.count} баганыг тааруулав («AI» тэмдэгтэй). Шалгаад засна уу.`
          : AI_NONE;

  return (
    <>
      {map.ignored.length > 0 ? (
        <p className="mb-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-800">
          {`${IGNORED_PREFIX}${map.ignored.join(", ")}${IGNORED_SUFFIX}`}
        </p>
      ) : null}
      {notice.errors.map((text, index) => (
        <p key={index} className={ERROR_LINE}>
          {text}
        </p>
      ))}
      {notice.missing.length > 0 ? (
        <div className={ERROR_LINE}>
          <p>{MISSING_TEXT}</p>
          <ul className="list-disc pl-5">
            {notice.missing.map((label, index) => (
              <li key={index}>{label}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <form onSubmit={onReread} noValidate className="mb-6 flex flex-wrap items-end gap-3 text-sm">
        {map.sheet_names.length > 1 ? (
          <label className="block">
            <span className="mb-1 block text-slate-600">Хуудас</span>
            <Select
              name="sheet"
              value={sheet}
              onChange={setSheet}
              options={map.sheet_names.map((name) => ({ value: name, label: name }))}
              ariaLabel="Хуудас"
            />
          </label>
        ) : (
          <input type="hidden" name="sheet" value={sheet} />
        )}
        <label className="block">
          <span className="mb-1 block text-slate-600">Толгой мөрийн тоо (1-10)</span>
          <input
            type="number"
            name="header_rows"
            min={1}
            max={10}
            value={headerRows}
            onChange={(event) => setHeaderRows(event.target.value)}
            className="w-28 rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </label>
        <button type="submit" disabled={reread.isPending} className={SECONDARY}>
          Дахин уншуулах
        </button>
      </form>

      <form onSubmit={onSubmit} noValidate className="space-y-6">
        <section>
          <h2 className="sec-title mb-3">Баганууд</h2>
          {map.ai_pending ? (
            <p
              role="status"
              aria-live="polite"
              className={aiLine?.status === "failed" ? AI_FAILED_BOX : AI_DONE_BOX}
            >
              {aiLine === null ? (
                <svg
                  data-ai-spinner
                  aria-hidden="true"
                  className="h-4 w-4 shrink-0 animate-spin"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={3}
                >
                  <path d="M12 3a9 9 0 1 0 9 9" strokeLinecap="round" />
                </svg>
              ) : null}
              <span>{aiText}</span>
            </p>
          ) : null}
          <div className="ptable ptable-fit">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-slate-500">
                  <th>Файлын багана</th>
                  <th>Ажилтны талбар</th>
                </tr>
              </thead>
              <tbody>
                {map.columns.map((column) => {
                  const index = String(column.index);
                  const label = column.label || `Багана ${column.index + 1}`;
                  const value = state.columns[index] ?? "";
                  return (
                    <tr key={column.index}>
                      <td className="font-medium">{label}</td>
                      <td>
                        <div className="flex items-center gap-2">
                          <Select
                            name={`col_${index}`}
                            value={value}
                            onChange={(key) => commit(setColumn(latest.current, column.index, key))}
                            options={columnOptions}
                            ariaLabel={`Багана: ${label}`}
                          />
                          {state.ai[index] !== undefined ? (
                            <span className={BADGE} title={AI_TITLE}>
                              AI
                            </span>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {map.columns.length === 0 ? (
                  <tr>
                    <td colSpan={2} className="py-6 text-center text-slate-500">
                      Толгой мөрөнд багана олдсонгүй.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </section>

        <section>
          <h2 className="sec-title mb-1">Анхдагч утга</h2>
          <p className="mb-3 text-sm text-slate-500">
            Файлын багана хоосон бол энэ утга орно. Бүх ажилтанд ижил утга өгөх бол энд бичнэ.{" "}
            <span className="whitespace-nowrap">* заавал</span>
          </p>
          <datalist id="department-options">
            {map.choices.departments.map((name, index) => (
              <option key={`${index}:${name}`} value={name} />
            ))}
          </datalist>
          <datalist id="position-options">
            {map.choices.positions.map((name, index) => (
              <option key={`${index}:${name}`} value={name} />
            ))}
          </datalist>
          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            <label className="block text-sm">
              <span className="mb-1 block">Анх ажилд орсон огноо *</span>
              <DatePicker
                name="default_start"
                value={state.defaults.start}
                onChange={(value) => setDefault("start", value)}
                ariaLabel="Анх ажилд орсон огноо"
              />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block">Хэлтэс *</span>
              <input
                type="text"
                name="default_department"
                list="department-options"
                value={state.defaults.department}
                onChange={(event) => setDefault("department", event.target.value)}
                className={INPUT}
              />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block">Албан тушаал *</span>
              <input
                type="text"
                name="default_position"
                list="position-options"
                value={state.defaults.position}
                onChange={(event) => setDefault("position", event.target.value)}
                className={INPUT}
              />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block">Салбар</span>
              <Select
                name="default_branch"
                value={state.defaults.branch}
                onChange={(value) => setDefault("branch", value)}
                options={[{ value: "", label: "" }, ...map.choices.branches.map((name) => ({ value: name, label: name }))]}
                ariaLabel="Салбар"
              />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block">Иргэншил</span>
              <Select
                name="default_citizenship"
                value={state.defaults.citizenship}
                onChange={(value) => setDefault("citizenship", value)}
                options={[{ value: "", label: "" }, ...map.choices.countries.map((name) => ({ value: name, label: name }))]}
                ariaLabel="Иргэншил"
              />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block">Ажлын нөхцөл</span>
              <Select
                name="default_work_conditions"
                value={state.defaults.work_conditions}
                onChange={(value) => setDefault("work_conditions", value)}
                options={[
                  { value: "", label: "" },
                  ...map.work_condition_choices.map((choice) => ({ value: choice, label: choice })),
                ]}
                ariaLabel="Ажлын нөхцөл"
              />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block">Огнооны хэлбэр</span>
              <Select
                name="date_format"
                value={state.dateFormat}
                onChange={(value) => commit({ ...latest.current, dateFormat: value })}
                options={map.date_formats.map((format) => ({ value: format.value, label: format.label }))}
                ariaLabel="Огнооны хэлбэр"
              />
            </label>
          </div>
        </section>

        <div className="flex flex-wrap items-center justify-end gap-3">
          <AppLink to={UPLOAD_PATH} className={SECONDARY}>
            Буцах
          </AppLink>
          <button type="submit" disabled={save.isPending} className={PRIMARY}>
            Урьдчилан харах
          </button>
        </div>
      </form>
    </>
  );
}
