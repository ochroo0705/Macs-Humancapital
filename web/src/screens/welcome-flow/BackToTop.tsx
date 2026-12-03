import { useEffect, useState } from "react";
import { copy } from "./copy";
import { canAnimate } from "./motion";

// How far down the page the visitor must be before the button appears, in pixels.
const SHOW_AFTER = 600;
// The button's size and its distance from the corner, in pixels (.w-top in welcome.css), plus a little air around it.
const BUTTON_SIZE = 44;
const BUTTON_INSET = 16;
const GAP = 8;

// A round button fixed to the bottom-right corner that scrolls back to the top. It appears only after the visitor
// has scrolled down, and scrolls smoothly only when motion is allowed.
export function BackToTop() {
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    // Hidden only while it would sit over the demo form card (on a phone, or a narrow window). Where the card leaves
    // room beside it, the button stays. The button is fixed at BUTTON_SIZE from the corner (see .w-top in welcome.css),
    // so its place is known even while it is not rendered.
    const update = () => {
      const card = document.querySelector<HTMLElement>(".w-demo-card")?.getBoundingClientRect();
      const left = window.innerWidth - BUTTON_INSET - BUTTON_SIZE - GAP;
      const top = window.innerHeight - BUTTON_INSET - BUTTON_SIZE - GAP;
      const overForm =
        !!card && card.right > left && card.left < window.innerWidth && card.bottom > top && card.top < window.innerHeight;
      setVisible(window.scrollY > SHOW_AFTER && !overForm);
    };
    update();
    window.addEventListener("scroll", update, { passive: true });
    return () => window.removeEventListener("scroll", update);
  }, []);

  if (!visible) {
    return null;
  }
  return (
    <button
      type="button"
      className="w-top"
      aria-label={copy.backToTop}
      title={copy.backToTop}
      onClick={() => window.scrollTo({ top: 0, behavior: canAnimate() ? "smooth" : "auto" })}
    >
      <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">
        <path d="M12 19V5M5 12l7-7 7 7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </button>
  );
}
