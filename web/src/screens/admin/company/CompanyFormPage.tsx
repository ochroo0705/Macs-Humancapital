import { useEffect, useRef, useState, type CSSProperties, type FormEvent } from "react";
import { useCompanyForm, useSaveCompany, type CompanyFormOut, type CompanyValues } from "../../../api/adminCompany";
import type { ApiFailure } from "../../../api/mutate";
import { AppLink } from "../../../lib/AppLink";
import { useUnsavedFlag, useUnsavedGuard } from "../../../lib/unsaved";
import { Forbidden, NotFound } from "../../../routes/ErrorPage";
import { SAVE_FAILED_TEXT } from "../../employee/PageForm";
import { ApprovalPicker } from "./ApprovalPicker";
import { CompanyFields } from "./CompanyFields";
import { firstErrorSection, valuesOf } from "./companyLogic";
import { LetterheadBlock } from "./LetterheadBlock";
import { ModuleSwitches } from "./ModuleSwitches";
import { SectionNav } from "./SectionNav";

// The company settings page (docs/UI_RULES.md §4h): one page of sections, one Save for the whole page. The section list
// beside the form jumps to a section; the section in view is marked by an IntersectionObserver (none when the browser
// has none). A save sends one multipart request (values, module switches and the logo), so a refused save writes nothing
// and keeps what was typed and the chosen file; it scrolls to the first section with an error. Leaving with unsaved
// edits asks first (useUnsavedGuard).

const PAGE_TITLE = "Байгууллагын тохиргоо";
const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const MAIN_TITLE = "Үндсэн мэдээлэл";
const LOADING = "Ачаалж байна…";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const SAVED_TEXT = "Хадгалагдлаа";
const SAVE_BUTTON = "Хадгалах";
const READ_ONLY_NOTE = "Зөвхөн харах эрхтэй.";
const FORM_ID = "company-form";
const SAVE_BUTTON_CLASS =
  "min-h-11 rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700 disabled:opacity-60";
// The gap between the app header's bottom edge and the section list, in px.
const NAV_GAP = 8;

type Errors = Record<string, string[]>;

// The sticky offset of the section list: the bottom of the app's header (it can wrap on a phone) plus a gap. Measured
// again when the header resizes or the window does. Null until measured; SectionNav then uses its own fallback.
function useNavTop(): number | null {
  const [top, setTop] = useState<number | null>(null);
  useEffect(() => {
    const header = document.querySelector<HTMLElement>("[data-app-header]");
    const measure = () => {
      const bottom = header ? Math.max(0, header.getBoundingClientRect().bottom) : 0;
      setTop(Math.round(bottom) + NAV_GAP);
    };
    measure();
    window.addEventListener("resize", measure);
    const observer = header && typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    if (header) observer?.observe(header);
    return () => {
      window.removeEventListener("resize", measure);
      observer?.disconnect();
    };
  }, []);
  return top;
}

// Scrolls to a section; the motion is off when the person asked for reduced motion.
function scrollToSection(key: string): void {
  const element = document.getElementById(`company-${key}`);
  if (!element) return;
  const query = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  element.scrollIntoView({ behavior: query?.matches ? "auto" : "smooth", block: "start" });
}

function titleOf(section: CompanyFormOut["sections"][number]): string {
  return section.title || (section.key === "main" ? MAIN_TITLE : section.key);
}

function sameValue(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

function withoutKey<T>(record: Record<string, T>, key: string): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([name]) => name !== key));
}

export function CompanyFormPage() {
  const query = useCompanyForm();
  const data = query.data;
  const save = useSaveCompany();
  const navTop = useNavTop();

  // What the person changed since the last load: only the changed keys. The logo is a file, kept apart.
  const [edits, setEdits] = useState<CompanyValues>({});
  const [logo, setLogo] = useState<File | null>(null);
  const [logoClear, setLogoClear] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Errors>({});
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const [savedNote, setSavedNote] = useState(false);
  const [pending, setPending] = useState(false);
  const [active, setActive] = useState("");
  // A ref, not state: a second click in the same tick sends nothing.
  const inFlight = useRef(false);

  const baseline: CompanyValues = data === undefined ? {} : valuesOf(data);
  const current: CompanyValues = { ...baseline, ...edits };
  const dirty =
    data !== undefined &&
    (logo !== null || logoClear || Object.keys(edits).some((name) => !sameValue(edits[name], baseline[name])));

  // The unsaved registry (unsaved.ts): the app's leave question and the browser's close guard read it.
  useUnsavedFlag("company-form", dirty);
  useUnsavedGuard();

  const formTitle = data === undefined ? undefined : PAGE_TITLE;
  useEffect(() => {
    if (formTitle === undefined) return;
    const previous = document.title;
    document.title = formTitle + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, [formTitle]);

  // The section in view: the top-most visible section. Without an IntersectionObserver none is marked active.
  useEffect(() => {
    if (data === undefined || typeof IntersectionObserver === "undefined") return;
    const headerOffset = navTop ?? 64;
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible.length > 0) setActive(visible[0].target.id.replace("company-", ""));
      },
      { rootMargin: `-${headerOffset}px 0px -60% 0px` },
    );
    for (const section of data.sections) {
      const element = document.getElementById(`company-${section.key}`);
      if (element) observer.observe(element);
    }
    return () => observer.disconnect();
  }, [data, navTop]);

  // Typing in a box drops that box's error and the saved note; the next save decides afresh.
  const change = (name: string, value: string | boolean | string[]) => {
    setEdits((prev) => ({ ...prev, [name]: value }));
    setSavedNote(false);
    setFieldErrors((prev) => (name in prev ? withoutKey(prev, name) : prev));
  };

  // A chosen file and a clear never go together: the server refuses both, so choosing a file unticks the clear.
  const chooseLogo = (file: File | null) => {
    setLogo(file);
    if (file) setLogoClear(false);
    setSavedNote(false);
  };
  const clearLogo = (on: boolean) => {
    setLogoClear(on && logo === null);
    setSavedNote(false);
  };

  const jump = (key: string) => {
    setActive(key);
    scrollToSection(key);
  };

  // A refused save: its field errors under their boxes, its form errors at the top, and the page scrolls to the first
  // section with an error. A stray error name that no box shows goes to the top as a message.
  const refuse = (form: CompanyFormOut, errors: Errors, messages: string[]) => {
    setSavedNote(false);
    setFieldErrors(errors);
    const names = new Set(form.sections.flatMap((section) => section.fields.map((field) => field.name)));
    const stray = Object.entries(errors)
      .filter(([name]) => !names.has(name))
      .flatMap(([, text]) => text);
    const all = [...messages, ...stray];
    setFormErrors(all.length > 0 ? all : Object.keys(errors).length > 0 ? [] : [SAVE_FAILED_TEXT]);
    const first = firstErrorSection(form, errors);
    if (first) {
      setActive(first);
      scrollToSection(first);
    }
  };

  // The values a save sends: every box of the page and the module switches, never the logo (it travels as a file).
  const payloadOf = (form: CompanyFormOut): CompanyValues => {
    const files = new Set(form.sections.flatMap((section) => section.fields.filter((f) => f.kind === "file").map((f) => f.name)));
    return Object.fromEntries(Object.entries({ ...valuesOf(form), ...edits }).filter(([name]) => !files.has(name)));
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (inFlight.current || data === undefined || !data.can_change) return;
    inFlight.current = true;
    setPending(true);
    try {
      const result = await save.mutateAsync({ values: payloadOf(data), logo, logoClear });
      if (result.ok) {
        // The save refreshed the form (the mutation waits for it), so the page shows the stored values.
        setEdits({});
        setLogo(null);
        setLogoClear(false);
        setFieldErrors({});
        setFormErrors([]);
        setSavedNote(true);
        return;
      }
      refuse(data, result.field_errors, result.form_errors);
    } catch (error) {
      const failure = error as Partial<ApiFailure>;
      refuse(data, failure.fieldErrors ?? {}, failure.formErrors ?? []);
    } finally {
      inFlight.current = false;
      setPending(false);
    }
  };

  // A user without the right is refused on the first request, and a missing page is not found (as the other admin pages).
  if (query.isError && data === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
  }

  const navStyle: CSSProperties | undefined =
    navTop === null ? undefined : ({ "--company-nav-top": `${navTop}px` } as CSSProperties);

  return (
    <>
      <nav className="flex flex-wrap items-center gap-2 text-sm" aria-label="Замын хэсэг">
        <AppLink to="/admin-app/" className="text-violet-700 hover:underline">
          Админ хэсэг
        </AppLink>
      </nav>

      {data === undefined ? (
        query.isError ? (
          <p role="alert" className="mt-4 text-sm text-red-600">
            {LOAD_FAILED}
          </p>
        ) : (
          <p className="mt-4 text-sm text-slate-500">{LOADING}</p>
        )
      ) : (
        <>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <h1 className="text-xl font-semibold">{PAGE_TITLE}</h1>
            {data.can_change ? (
              <button type="submit" form={FORM_ID} disabled={pending} className={SAVE_BUTTON_CLASS}>
                {SAVE_BUTTON}
              </button>
            ) : (
              <p className="text-sm text-slate-600">{READ_ONLY_NOTE}</p>
            )}
          </div>

          <div className="mt-4 lg:flex lg:items-start lg:gap-8" style={navStyle}>
            <SectionNav
              sections={data.sections.map((section) => ({ key: section.key, title: titleOf(section) }))}
              activeKey={active}
              onJump={jump}
            />

            <form id={FORM_ID} noValidate className="mt-6 min-w-0 flex-1 space-y-10 lg:mt-0" onSubmit={submit}>
              {formErrors.length > 0 ? (
                <div role="alert" className="rounded bg-red-50 p-2 text-sm text-red-700">
                  {formErrors.map((message, index) => (
                    <p key={index}>{message}</p>
                  ))}
                </div>
              ) : null}
              {savedNote ? (
                <p role="status" className="text-sm text-emerald-700">
                  {SAVED_TEXT}
                </p>
              ) : null}

              {data.sections.map((section) => {
                const headingId = `company-${section.key}-title`;
                const disabled = !data.can_change;
                const multichoice = section.fields.filter((field) => field.kind === "multichoice");
                return (
                  <section
                    key={section.key}
                    id={`company-${section.key}`}
                    aria-labelledby={headingId}
                    className="space-y-4"
                    style={{ scrollMarginTop: "var(--company-nav-top, 4rem)" }}
                  >
                    <div>
                      <h2 id={headingId} className="text-lg font-semibold">
                        {titleOf(section)}
                      </h2>
                      {section.description ? <p className="mt-1 text-sm text-slate-600">{section.description}</p> : null}
                    </div>

                    {section.key === "letterhead" ? (
                      <LetterheadBlock
                        fields={section.fields}
                        values={current}
                        errors={fieldErrors}
                        disabled={disabled || pending}
                        form={data}
                        logo={logo}
                        logoClear={logoClear}
                        onChange={change}
                        onLogo={chooseLogo}
                        onLogoClear={clearLogo}
                      />
                    ) : (
                      <CompanyFields
                        fields={section.fields}
                        values={current}
                        errors={fieldErrors}
                        disabled={disabled || pending}
                        onChange={change}
                      />
                    )}

                    {section.key !== "letterhead"
                      ? multichoice.map((field) => (
                          <ApprovalPicker
                            key={field.name}
                            field={field}
                            value={current[field.name] ?? []}
                            disabled={disabled || pending}
                            error={fieldErrors[field.name]}
                            onChange={(next) => change(field.name, next)}
                          />
                        ))
                      : null}

                    {section.key === "modules" ? (
                      <ModuleSwitches
                        modules={data.modules}
                        values={current}
                        disabled={disabled || pending}
                        onChange={(key, on) => change(`module_${key}`, on)}
                      />
                    ) : null}
                  </section>
                );
              })}
            </form>
          </div>
        </>
      )}
    </>
  );
}
