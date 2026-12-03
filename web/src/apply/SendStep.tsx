// The last step: the typed values as cards, the notice with its line breaks, the two ticks and «Илгээх».
// Classes and texts copied from employees/selfform/apply.html and the summary cards of selfform_apply.js.
import { sendEnabled, type SummaryGroup } from "./formState";
import { MSG_EMPTY } from "./messages";

type Props = {
  groups: SummaryGroup[];
  notice: string;
  agreed: boolean;
  consent: boolean;
  // True from the first press until the server answers; the button stays off meanwhile.
  submitting: boolean;
  onAgreed: (value: boolean) => void;
  onConsent: (value: boolean) => void;
};

const TICK = "mt-1 h-5 w-5 shrink-0";
const TICK_ROW = "flex min-h-11 items-start gap-3 text-base";

export function SendStep({ groups, notice, agreed, consent, submitting, onAgreed, onConsent }: Props) {
  return (
    <section className="grid gap-5">
      <h2 tabIndex={-1} className="text-xl font-semibold">
        Шалгах ба илгээх
      </h2>
      <div className="grid gap-4">
        <h3 className="text-lg font-semibold">Оруулсан мэдээлэл</h3>
        <p className="text-base text-slate-600">Доорх мэдээллээ нягтлаарай. Буруу бол өмнөх алхам руу буцаж засна уу.</p>
        <div className="grid gap-4">
          {groups.length === 0 && <p className="text-base text-slate-600">{MSG_EMPTY}</p>}
          {groups.map((group, i) => (
            <div key={`${i}:${group.title}`} className="grid gap-2 rounded-lg border border-slate-200 bg-surface p-4">
              <h4 className="text-base font-semibold">{group.title}</h4>
              <dl className="grid gap-2 text-base">
                {group.items.map((item, j) => (
                  <div key={`${j}:${item.label}`} className="grid gap-2">
                    <dt className="text-sm text-slate-600">{item.label}</dt>
                    <dd className="break-words font-medium">{item.value}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ))}
        </div>
      </div>
      <div className="whitespace-pre-line rounded-lg border border-slate-200 bg-surface p-4 text-base">{notice}</div>
      <label className={TICK_ROW}>
        <input
          type="checkbox"
          name="agreed_correct"
          checked={agreed}
          onChange={(event) => onAgreed(event.target.checked)}
          className={TICK}
        />
        <span>Оруулсан мэдээлэл бодит, зөв гэдгийг баталж байна.</span>
      </label>
      <label className={TICK_ROW}>
        <input
          type="checkbox"
          name="consent"
          checked={consent}
          onChange={(event) => onConsent(event.target.checked)}
          className={TICK}
        />
        <span>Дээрх мэдээллийг боловсруулахыг зөвшөөрч байна.</span>
      </label>
      <div>
        <button
          type="submit"
          disabled={submitting || !sendEnabled(agreed, consent)}
          className="min-h-11 rounded-lg bg-violet-600 px-6 py-3 text-base font-medium text-white hover:bg-violet-700 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Илгээх
        </button>
      </div>
    </section>
  );
}
