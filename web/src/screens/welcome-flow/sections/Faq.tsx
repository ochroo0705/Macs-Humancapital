import { useRef } from "react";
import { copy } from "../copy";
import { useRuleReveal } from "../useRuleReveal";
import "./faq.css";

// FAQ: native <details> items, so it works with the keyboard and without script. Rows rise and their rules draw once as the list scrolls in.
export function Faq() {
  const sectionRef = useRef<HTMLElement>(null);
  useRuleReveal(sectionRef, ".w-faq-item");
  return (
    <section id="faq" data-tone="dark" className="w-faq" aria-labelledby="faq-title" ref={sectionRef}>
      <div className="w-container">
        <h2 className="w-faq-title" id="faq-title">
          {copy.faq.title}
        </h2>
        <div className="w-faq-list">
          {copy.faq.items.map((item) => (
            <details key={item.q} className="w-faq-item w-ruled">
              <summary className="w-faq-q">{item.q}</summary>
              <p className="w-faq-a">{item.a}</p>
            </details>
          ))}
        </div>
      </div>
    </section>
  );
}
