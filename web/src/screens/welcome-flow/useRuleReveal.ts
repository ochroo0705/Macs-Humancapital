import { useGSAP } from "@gsap/react";
import type { RefObject } from "react";
import { EASE, ScrollTrigger, canAnimate, gsap, registerGsap } from "./motion";

// Ruled rows that rise into place while their top rule draws from the left, once, as the list scrolls into view.
// Used by the FAQ, the "Included in MACS" facts and the "Who it is for" sizes. The idea (rows rise a few pixels while a
// hairline draws across) is a common editorial pattern; the values here are this page's own.
//
// Static by default: the rows are fully visible and ruled in the markup and CSS. This hook hides them from JavaScript only
// after the trigger exists, and only when canAnimate(). The rule is the row's `--w-rule` variable (0 to 1), read by the
// `.w-ruled` background in welcome.css, so the same element keeps its own border-free look when motion is off.
const HIDDEN = { opacity: 0, y: 10, "--w-rule": 0 };

function clearInline(items: HTMLElement[]) {
  for (const item of items) {
    item.style.removeProperty("opacity");
    item.style.removeProperty("transform");
    item.style.removeProperty("translate");
    item.style.removeProperty("--w-rule");
  }
}

export function useRuleReveal(scopeRef: RefObject<HTMLElement | null>, itemSelector: string) {
  useGSAP(
    () => {
      const root = scopeRef.current;
      if (!root || !canAnimate()) {
        return;
      }
      const items = Array.from(root.querySelectorAll<HTMLElement>(itemSelector));
      if (items.length === 0) {
        return;
      }
      let tween: gsap.core.Tween | undefined;
      let trigger: ScrollTrigger | undefined;
      try {
        registerGsap();
        // The tween and the trigger come first. Nothing is hidden until both exist.
        tween = gsap.fromTo(
          items,
          HIDDEN,
          { opacity: 1, y: 0, "--w-rule": 1, duration: 0.7, ease: EASE, stagger: 0.07, paused: true, immediateRender: false },
        );
        trigger = ScrollTrigger.create({ trigger: root, start: "top 85%", once: true, animation: tween });
        gsap.set(items, HIDDEN);
      } catch {
        trigger?.kill(true);
        tween?.kill();
        clearInline(items);
        return;
      }
      return () => {
        trigger?.kill(true);
        tween?.kill();
        clearInline(items);
      };
    },
    { scope: scopeRef },
  );
}
