import { copy } from "./copy";
import { TLink } from "../../lib/viewTransition";

// Slim bar on the dark tone. The brand links to the top of this page (#hero), never to the app root. The section links
// show from 640px up; on phones only the login and demo actions stay.
export function TopBar() {
  return (
    <header className="w-topbar" data-tone="dark">
      <div className="w-container w-topbar-inner">
        <a className="w-brand" href="#hero">
          {copy.brand}
        </a>
        <nav className="w-topbar-nav" aria-label={copy.nav.label}>
          {copy.nav.sections.map((item) => (
            <a key={item.href} className="w-link w-link-section" href={item.href}>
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
