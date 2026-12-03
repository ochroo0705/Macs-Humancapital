import { useGSAP } from "@gsap/react";
import { useEffect, useRef } from "react";
import { copy } from "../copy";
import { EASE, ScrollTrigger, canAnimate, gsap, registerGsap } from "../motion";
import "./more.css";

// Removes the inline styles motion may have written. The static CSS and the markup are untouched.
function clearInline(items: HTMLElement[]) {
  for (const item of items) {
    item.style.removeProperty("opacity");
    item.style.removeProperty("transform");
  }
}

// "More": the other things MACS Human Capital does, in three groups (getting started, every day, hiring and oversight).
// Each group is a heading beside a two-column list, separated by thin rules, not a grid of boxes.
// Static by default: every item is fully visible in the markup. Motion (one soft reveal as each group scrolls in)
// runs only when canAnimate(). Hidden states are set from JavaScript after the trigger exists.
export function More() {
  const sectionRef = useRef<HTMLElement>(null);
  // Undoes the motion set up in the last effect run. useGSAP's revert does not clear the inline state that
  // gsap.set wrote on a paused tween's targets, so the cleanup is explicit.
  const undoRef = useRef<(() => void) | undefined>(undefined);

  useGSAP(
    () => {
      const root = sectionRef.current;
      if (!root || !canAnimate()) {
        return;
      }
      const groups = Array.from(root.querySelectorAll<HTMLElement>("[data-more-group]"));
      if (groups.length === 0) {
        return;
      }

      const all: HTMLElement[] = [];
      const tweens: gsap.core.Tween[] = [];
      const triggers: ScrollTrigger[] = [];
      const undo = () => {
        triggers.forEach((trigger) => trigger.kill(true));
        tweens.forEach((tween) => tween.kill());
        clearInline(all);
      };
      try {
        registerGsap();
        // For each group the tween and the trigger come first. Nothing is hidden until all of them exist.
        for (const group of groups) {
          const items = Array.from(group.querySelectorAll<HTMLElement>("[data-more-card]"));
          all.push(...items);
          const tween = gsap.fromTo(
            items,
            { opacity: 0, y: 16 },
            { opacity: 1, y: 0, duration: 0.6, ease: EASE, stagger: 0.08, paused: true, immediateRender: false },
          );
          tweens.push(tween);
          triggers.push(ScrollTrigger.create({ trigger: group, start: "top 85%", once: true, animation: tween }));
        }
        gsap.set(all, { opacity: 0, y: 16 });
        undoRef.current = undo;
      } catch {
        // If GSAP fails part-way, drop what was built and leave every item visible.
        undo();
      }
    },
    { scope: sectionRef },
  );

  useEffect(() => {
    return () => {
      undoRef.current?.();
      undoRef.current = undefined;
    };
  }, []);

  return (
    <section id="more" data-tone="dark" className="w-more" ref={sectionRef}>
      <div className="w-container">
        <h2 className="w-more-title">{copy.more.title}</h2>
        {copy.more.groups.map((group) => (
          <div key={group.title} className="w-more-group" data-more-group>
            <h3 className="w-more-group-title">{group.title}</h3>
            <ul className="w-more-grid">
              {group.items.map((item) => (
                <li key={item.title} className="w-more-card" data-more-card>
                  <h4 className="w-more-card-title">{item.title}</h4>
                  <p className="w-more-card-text">{item.text}</p>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}
