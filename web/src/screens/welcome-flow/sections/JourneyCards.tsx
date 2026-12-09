import { copy } from "../copy";
import { DeviceFrame } from "../mock/DeviceFrame";

// The four small product screens of the morning (request, approval, order, calendar). Each is a static, finished
// screen inside the same window frame as the assistant and report mocks; Journey.tsx reveals them by scroll through the
// data-anim hooks and never removes text. Every frame is one labelled image for assistive technology.

function Check() {
  return (
    <svg className="jc-check" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
      <path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function RequestCard() {
  const c = copy.journey.cards.request;
  return (
    <DeviceFrame label={c.frame}>
      <div className="jc">
        <p className="jc-title">{c.title}</p>
        <dl className="jc-fields">
          {c.fields.map(([term, value]) => (
            <div key={term} className="jc-field" data-anim="req-row">
              <dt>{term}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        <span className="jc-btn" data-anim="req-btn">
          <span className="jc-btn-label" data-anim="req-label" aria-hidden="true">
            {c.button}
          </span>
          <span className="jc-btn-done" data-anim="req-done">
            <Check />
            {c.sent}
          </span>
        </span>
      </div>
    </DeviceFrame>
  );
}

export function ApproveCard() {
  const c = copy.journey.cards.approve;
  return (
    <DeviceFrame label={c.frame}>
      <div className="jc">
        <div className="jc-person" data-anim="appr-row">
          <p className="jc-person-name">{c.person}</p>
          <p className="jc-person-detail">{c.detail}</p>
        </div>
        <div className="jc-actions">
          <span className="jc-btn" data-anim="appr-btn">
            <span className="jc-btn-label" data-anim="appr-label" aria-hidden="true">
              {c.approve}
            </span>
            <span className="jc-btn-done" data-anim="appr-done">
              <Check />
              {c.approved}
            </span>
          </span>
          <span className="jc-btn jc-btn--quiet">{c.decline}</span>
        </div>
      </div>
    </DeviceFrame>
  );
}

// The order on the organisation's own Word template: a letterhead, the type, three filled rows and the signed stamp.
// The rows and the stamp carry the motion hooks. The sheet carries no legal wording, only invented sample values.
export function TemplateCard() {
  const c = copy.journey.cards.template;
  return (
    <DeviceFrame label={c.frame}>
      <div className="jc jc-doc" data-anim="tpl-sheet">
        <p className="jc-doc-head">{c.letterhead}</p>
        <p className="jc-doc-title">{c.title}</p>
        <p className="jc-person-detail jc-doc-type">{c.type}</p>
        {c.rows.map(([label, value]) => (
          <p key={label} className="jc-doc-row" data-anim="tpl-row">
            <span>{label}</span>
            <strong>{value}</strong>
          </p>
        ))}
        <span className="jc-doc-stamp" data-anim="tpl-stamp">
          <Check /> {c.stamp}
        </span>
      </div>
    </DeviceFrame>
  );
}

export function OrderCard() {
  const c = copy.journey.cards.order;
  return (
    <DeviceFrame label={c.frame}>
      <div className="jc jc-sheet">
        <p className="jc-title">{c.title}</p>
        <p className="jc-person-detail">{c.detail}</p>
        <p className="jc-balance">
          {c.balanceLabel}{" "}
          <strong data-anim="order-balance" data-final={c.balanceAfter}>
            {c.balanceAfter}
          </strong>{" "}
          {c.balanceUnit}
        </p>
        <span className="jc-line" data-anim="order-line" />
        <span className="jc-line jc-line--short" data-anim="order-line" />
        <span className="jc-line" data-anim="order-line" />
        <span className="jc-seal" data-anim="order-seal">
          <Check />
        </span>
      </div>
    </DeviceFrame>
  );
}

const DAYS = Array.from({ length: 14 }, (_, i) => i);
// Which days each person is away. Б. Саруул's three days are the ones that fill in; the others are already there.
const AWAY: number[][] = [[4, 5, 6], [9, 10], [1, 2, 3]];

export function CalendarCard() {
  const c = copy.journey.cards.calendar;
  return (
    <DeviceFrame label={c.frame}>
      <div className="jc jc-cal" aria-hidden="true">
        {c.rows.map((name, row) => (
          <div key={name} className="jc-cal-row">
            <span className="jc-cal-name">{name}</span>
            <span className="jc-cal-days">
              {DAYS.map((day) => (
                <span key={day} className="jc-cal-day">
                  {AWAY[row].includes(day) ? (
                    <span className={row === 0 ? "jc-cal-fill jc-cal-fill--lead" : "jc-cal-fill"} data-anim={row === 0 ? "cal-cell" : undefined} />
                  ) : null}
                </span>
              ))}
            </span>
          </div>
        ))}
      </div>
    </DeviceFrame>
  );
}
