import { useRef } from "react";
import { copy } from "../copy";
import { useRuleReveal } from "../useRuleReveal";
import "./fit.css";

// "Who it is for": copy only. Dark tone. Each size rises and its rule draws once as it scrolls in.
export function Fit() {
  const sectionRef = useRef<HTMLElement>(null);
  useRuleReveal(sectionRef, ".w-fit-size");
  return (
    <section id="fit" data-tone="dark" className="w-fit-section" ref={sectionRef}>
      <div className="w-container">
        <h2 className="w-fit-title">{copy.fit.title}</h2>
        <ul className="w-fit-sizes">
          {copy.fit.sizes.map((item) => (
            <li key={item.title} className="w-fit-size w-ruled">
              <h3 className="w-fit-size-title">{item.title}</h3>
              <p className="w-fit-text">{item.text}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
