// The self-form itself: the intro, the HR note, the form-wide error box, the four steps, and the sticky stepper.
// Holds the typed values (a reducer), the photo (a File, never autosaved), the ticks, the step, and the send.
// Text and classes copied from employees/selfform/apply.html and app/static/js/selfform_apply.js.
import { useEffect, useReducer, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { submitForm, type SubmitResult } from "./api";
import { EducationStep } from "./EducationStep";
import { FamilyStep } from "./FamilyStep";
import { PersonStep } from "./PersonStep";
import { SendStep } from "./SendStep";
import { Stepper } from "./Stepper";
import {
  PERSON_TITLE,
  blankRow,
  errorsOnScreen,
  initialValues,
  reducer,
  summaryOf,
  toAnswers,
  type ApplyPageOut,
  type SummaryGroup,
} from "./formState";
import { enterAction, firstErrorStep, STEPS } from "./steps";
import { useAutosave } from "./useAutosave";
import { MSG_FAILED } from "./messages";

type Props = {
  token: string;
  page: ApplyPageOut;
  // Errors and form-wide lines to show at first (the app may pass them back after a refusal); a refusal in this form is
  // handled here and does not come back through onSubmitted.
  errors?: Record<string, string[]>;
  whole?: string[];
  // Called once the send has ended for good: done, closed, not found or too many. Failed and too-large sends stay on
  // the form (the link is still open), and a refusal reopens the first step with an error.
  onSubmitted: (result: SubmitResult) => void;
};

type Phase = "editing" | "sending" | "ended";

export function ApplyForm({ token, page: initialPage, errors: initialErrors, whole: initialWhole, onSubmitted }: Props) {
  const [view, setView] = useState(() => ({
    page: initialPage,
    errors: initialErrors ?? {},
    whole: initialWhole ?? [],
  }));
  // Values are never reset from a page: a refusal changes the fields' errors, not what was typed.
  const [values, dispatch] = useReducer(reducer, initialPage, initialValues);
  const [step, setStep] = useState(() => firstErrorStep(initialErrors ?? {}));
  const [ticks, setTicks] = useState({ agreed: initialPage.agreed_correct, consent: initialPage.consent });
  const [photo, setPhoto] = useState<File | null>(null);
  const [phase, setPhase] = useState<Phase>("editing");
  // Set synchronously on the first press, so a second press before a re-render sends nothing.
  const sending = useRef(false);
  const stepBox = useRef<HTMLDivElement>(null);
  const shownStep = useRef(step);

  const autosave = useAutosave({ token, values, enabled: phase === "editing" });
  const { page } = view;

  // A step change moves focus to the step's heading (the first step on mount is left alone).
  useEffect(() => {
    if (shownStep.current === step) return;
    shownStep.current = step;
    stepBox.current?.querySelector<HTMLElement>("h2")?.focus();
  }, [step]);

  function goTo(next: number) {
    if (next < 0 || next >= STEPS.length) return;
    setStep(next);
    autosave.flush();
  }

  function onKeyDown(event: KeyboardEvent<HTMLFormElement>) {
    if (event.key !== "Enter" || event.nativeEvent.isComposing) return;
    const tag = event.target instanceof HTMLElement ? event.target.tagName : "";
    if (enterAction(step, STEPS.length - 1, tag) === "next") {
      event.preventDefault();
      goTo(step + 1);
    }
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sending.current || !(ticks.agreed && ticks.consent)) return;
    sending.current = true;
    setPhase("sending");
    // The values as they were sent: the server's row numbers refer to these (blank rows dropped), not to the screen.
    const sent = values;
    const result = await submitForm(token, {
      answers: toAnswers(sent),
      agreedCorrect: ticks.agreed,
      consent: ticks.consent,
      noticeDigest: page.notice_digest,
      photo,
    });
    if (result.kind === "refused") {
      // Everything typed stays; the photo and the ticks come back as the server left them (the photo is not kept).
      sending.current = false;
      setPhase("editing");
      const shown = errorsOnScreen(result.errors, sent);
      setView({ page: result.page, errors: shown, whole: result.whole });
      setTicks({ agreed: result.page.agreed_correct, consent: result.page.consent });
      setPhoto(null);
      setStep(firstErrorStep(shown));
      return;
    }
    if (result.kind === "failed" || result.kind === "tooLarge") {
      // The link is still open: the person can send again.
      sending.current = false;
      setPhase("editing");
      const lines = (result.kind === "tooLarge" ? [result.detail] : result.lines).filter((line) => line.trim() !== "");
      setView((current) => ({ ...current, whole: lines.length > 0 ? lines : [MSG_FAILED] }));
      return;
    }
    setPhase("ended");
    onSubmitted(result);
  }

  function summaryGroups(): SummaryGroup[] {
    const groups = summaryOf(values, {
      person: page.person_fields,
      education: page.education_template.fields,
      family: page.family_template.fields,
      contact: page.contact_fields,
    });
    if (!photo) return groups;
    // The chosen photo is listed with the person block, by its file name.
    const item = { label: "Зураг", value: photo.name };
    const first = groups[0];
    if (first && first.title === PERSON_TITLE) return [{ ...first, items: [...first.items, item] }, ...groups.slice(1)];
    return [{ title: PERSON_TITLE, items: [item] }, ...groups];
  }

  const onSet = (path: string, value: string) => dispatch({ type: "set", path, value });
  const current = STEPS[step];

  return (
    <main className="mx-auto max-w-2xl px-4 py-6 sm:py-8">
      <h1 className="text-2xl font-semibold">Ажилтны мэдээллийн маягт</h1>
      <p className="mt-3 text-base text-slate-600">
        Заавал бөглөх талбарт <span className="text-red-600">*</span> тэмдэг тавьсан. Мэдээллээ бөглөөд эцэст нь илгээнэ үү.
        Оруулсан зүйл автоматаар хадгалагдана.
      </p>

      {page.hr_note && (
        <div className="mt-5 rounded-lg border border-amber-300 bg-amber-50 p-4 text-base text-amber-900">
          <p className="font-semibold">HR-ийн тэмдэглэл</p>
          <p className="mt-2 whitespace-pre-line">{page.hr_note}</p>
        </div>
      )}

      {view.whole.length > 0 && (
        <div className="mt-5 rounded-lg bg-red-50 p-4 text-base text-red-700" role="alert">
          {view.whole.map((line, i) => (
            <p key={i}>{line}</p>
          ))}
        </div>
      )}

      <form noValidate onSubmit={send} onKeyDown={onKeyDown} className="mt-8 grid gap-10">
        <div ref={stepBox}>
          {current === "person" && (
            <PersonStep
              fields={page.person_fields}
              values={values.person}
              errors={view.errors}
              hasPhoto={page.has_photo}
              photo={photo}
              onSet={onSet}
              onPhoto={setPhoto}
            />
          )}
          {current === "education" && (
            <EducationStep
              rows={values.education}
              template={page.education_template.fields}
              max={page.max_education}
              errors={view.errors}
              onSet={onSet}
              onAdd={() =>
                dispatch({ type: "addRow", section: "education", row: blankRow(page.education_template.fields) })
              }
              onRemove={(index) => dispatch({ type: "removeRow", section: "education", index })}
            />
          )}
          {current === "family-contact" && (
            <FamilyStep
              rows={values.family}
              template={page.family_template.fields}
              max={page.max_family}
              contactFields={page.contact_fields}
              values={values.contact}
              errors={view.errors}
              onSet={onSet}
              onAdd={() => dispatch({ type: "addRow", section: "family", row: blankRow(page.family_template.fields) })}
              onRemove={(index) => dispatch({ type: "removeRow", section: "family", index })}
            />
          )}
          {current === "check-send" && (
            <SendStep
              groups={summaryGroups()}
              notice={page.notice}
              agreed={ticks.agreed}
              consent={ticks.consent}
              submitting={phase !== "editing"}
              onAgreed={(agreed) => setTicks((t) => ({ ...t, agreed }))}
              onConsent={(consent) => setTicks((t) => ({ ...t, consent }))}
            />
          )}
        </div>
        <Stepper
          step={step + 1}
          total={STEPS.length}
          status={autosave.text}
          onBack={() => goTo(step - 1)}
          onNext={() => goTo(step + 1)}
        />
      </form>
    </main>
  );
}
