import { copy } from "../copy";
import "./macs.css";

// "Included in MACS": the page's main difference, so it sits right after the hero. Static copy, no script and no
// motion. Light tone. Left: how the module joins MACS and that MACS XE4 keeps running. Right: the facts a buyer asks first.
export function Macs() {
  return (
    <section id="macs" data-tone="light" className="w-macs">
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
              <div key={fact.term} className="w-macs-row">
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
