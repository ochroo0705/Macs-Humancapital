import { useState } from "react";
import { copy } from "../copy";
import { DeviceFrame } from "./DeviceFrame";
import "./feature-visuals.css";

const T = copy.features.template.visual;
const I = copy.features.import.visual;
const S = copy.features.selfForm.visual;
const L = copy.features.law.visual;

// The order template: pick a type and the Word sheet beside it is filled for that type. Invented sample values; the
// sheet carries no legal wording. Works without a request.
export function TemplateVisual() {
  const [picked, setPicked] = useState(0);
  const type = T.types[picked];
  return (
    <DeviceFrame label={T.frame} decorative>
      <div className="fv-template">
        <div className="fv-pick" role="group" aria-label={T.pickLabel}>
          {T.types.map((item, index) => (
            <button
              key={item.name}
              type="button"
              className={index === picked ? "fv-pick-item is-on" : "fv-pick-item"}
              aria-pressed={index === picked}
              onClick={() => setPicked(index)}
            >
              {item.name}
            </button>
          ))}
        </div>
        <div className="fv-sheet" data-testid="fv-sheet">
          <p className="fv-sheet-head">{T.letterhead}</p>
          <p className="fv-sheet-title">
            {T.orderTitle} {T.orderNo}
          </p>
          <p className="fv-sheet-type">{type.name}</p>
          <dl className="fv-sheet-rows">
            <div>
              <dt>{T.person.label}</dt>
              <dd>{T.person.value}</dd>
            </div>
            <div>
              <dt>{type.label}</dt>
              <dd>{type.value}</dd>
            </div>
            <div>
              <dt>{T.date.label}</dt>
              <dd>{T.date.value}</dd>
            </div>
          </dl>
          <p className="fv-sheet-sign">
            <span>{T.signature}</span>
            <span className="fv-stamp">✓ {T.signed}</span>
          </p>
          <p className="fv-formats">
            {T.formats.map((format) => (
              <span key={format}>{format}</span>
            ))}
          </p>
        </div>
      </div>
    </DeviceFrame>
  );
}

export function ImportVisual() {
  return (
    <DeviceFrame label={I.frame}>
      <div className="fv-import">
        <div className="fv-map">
          <p className="fv-map-head">
            <span>{I.columnsTitle}</span>
            <span>{I.fieldsTitle}</span>
          </p>
          {I.mapping.map((row) => (
            <p key={row.from} className="fv-map-row">
              <span className="fv-map-from">{row.from}</span>
              <span aria-hidden="true">→</span>
              <span className="fv-map-to">{row.to}</span>
            </p>
          ))}
        </div>
        <div className="fv-preview">
          <p className="fv-preview-title">{I.previewTitle}</p>
          <p className="fv-preview-count">{I.previewCount}</p>
          <label className="fv-confirm">
            <span>{I.confirmLabel}</span>
            <span className="fv-confirm-box">{I.confirmValue}</span>
          </label>
          <span className="fv-run">{I.run}</span>
        </div>
      </div>
    </DeviceFrame>
  );
}

export function SelfFormVisual() {
  return (
    <div className="fv-phone" role="img" aria-label={S.frame}>
      <p className="fv-phone-title">{S.title}</p>
      {S.fields.map((field) => (
        <p key={field.label} className="fv-field">
          <span className="fv-field-label">{field.label}</span>
          <span className="fv-field-value">{field.value}</span>
        </p>
      ))}
      <span className="fv-run">{S.submit}</span>
      <ol className="fv-stages">
        {S.stages.map((stage, index) => (
          <li key={stage} className={index === S.activeStage ? "is-on" : index < S.activeStage ? "is-done" : ""}>
            {stage}
          </li>
        ))}
      </ol>
    </div>
  );
}

export function LawVisual() {
  return (
    <DeviceFrame label={L.frame}>
      <div className="fv-law">
        {L.rules.map((rule) => (
          <div key={rule.title} className={"isNew" in rule && rule.isNew ? "fv-rule is-new" : "fv-rule"}>
            <p className="fv-rule-title">
              {rule.title}
              <span>{rule.validity}</span>
            </p>
            {L.fields.map((field) => (
              <p key={field} className="fv-rule-row">
                <span>{field}</span>
                <span className="fv-rule-bar" aria-hidden="true" />
              </p>
            ))}
          </div>
        ))}
        <span className="fv-add">{L.addRule}</span>
      </div>
    </DeviceFrame>
  );
}
