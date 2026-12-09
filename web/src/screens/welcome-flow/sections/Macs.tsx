import { useRef } from "react";
import { copy } from "../copy";
import { useRuleReveal } from "../useRuleReveal";
import "./macs.css";

// "Included in MACS": the page's main difference, so it sits right after the hero. Copy only; the fact rows rise and their rules
// draw once as they scroll in. Light tone. Left: how the module joins MACS and that MACS XE4 keeps running. Right: the facts a buyer asks first.
export function Macs() {
  const sectionRef = useRef<HTMLElement>(null);
  useRuleReveal(sectionRef, ".w-macs-row");
  return (
    <section id="macs" data-tone="dark" className="w-macs" ref={sectionRef}>
      <div className="w-container w-macs-inner">
        <div className="w-macs-lead">
          <h2 className="w-macs-title">{copy.macs.title}</h2>
          <p className="w-macs-text">{copy.macs.lead}</p>
          <h3 className="w-macs-xe4-title">{copy.macs.xe4Title}</h3>
          <p className="w-macs-text">{copy.macs.xe4Text}</p>
        </div>
        <div className="w-macs-facts">
          <h3 className="w-macs-facts-title">{copy.macs.factsTitle}</h3>
          <dl className="w-macs-list">
            {copy.macs.facts.map((fact) => (
              <div key={fact.term} className="w-macs-row w-ruled">
                <dt className="w-macs-term">{fact.term}</dt>
                <dd className="w-macs-desc">{fact.text}</dd>
              </div>
            ))}
          </dl>
        </div>
      </div>
    </section>
  );
}
