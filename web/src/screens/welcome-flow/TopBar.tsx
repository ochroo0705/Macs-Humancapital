import { useEffect, useState } from "react";
import { copy } from "./copy";
import { TLink } from "../../lib/viewTransition";

// Sections that mark where the visitor is. Only the ones in the nav get a highlighted link; the others (hero, demo) just clear it.
const SPY_IDS = ["hero", "macs", "showcase", "faq", "demo"];
const NAV_IDS = copy.nav.sections.map((item) => item.href.slice(1));

// Slim bar on the dark tone, always visible (sticky), over the page's moving background. The brand links to the top of this page
// (#hero), never to the app root. The section links show from 640px up; on phones only the login and demo actions stay.
// Scroll-spy: the link of the section under a line 40% down the screen is marked (aria-current). A hairline appears under
// the bar once the page has scrolled.
export function TopBar() {
  const [active, setActive] = useState<string | null>(null);
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    let frame = 0;
    const update = () => {
      frame = 0;
      setScrolled(window.scrollY > 8);
      const probe = window.innerHeight * 0.4;
      let current: string | null = null;
      for (const id of SPY_IDS) {
        const el = document.getElementById(id);
        if (el && el.getBoundingClientRect().top <= probe) {
          current = id;
        }
      }
      setActive(current && NAV_IDS.includes(current) ? current : null);
    };
    const onScroll = () => {
      if (!frame) {
        frame = window.requestAnimationFrame(update);
      }
    };
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      if (frame) {
        window.cancelAnimationFrame(frame);
      }
    };
  }, []);

  return (
    <header className={scrolled ? "w-topbar is-scrolled" : "w-topbar"} data-tone="dark">
      <div className="w-container w-topbar-inner">
        <a className="w-brand" href="#hero">
          {copy.brand}
        </a>
        <nav className="w-topbar-nav" aria-label={copy.nav.label}>
          {copy.nav.sections.map((item) => (
            <a
              key={item.href}
              className="w-link w-link-section"
              href={item.href}
              aria-current={active === item.href.slice(1) ? "true" : undefined}
            >
              {item.label}
            </a>
          ))}
          <TLink className="w-link" to="/login">
            {copy.login}
          </TLink>
          <a className="w-button" href="#demo">
            {copy.demoCta}
          </a>
        </nav>
      </div>
    </header>
  );
}
