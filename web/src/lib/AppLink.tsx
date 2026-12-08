import type { AnchorHTMLAttributes, ReactNode } from "react";
import { TLink } from "./viewTransition";

// Fragment-only, query-only, and absolute targets (http:, mailto:, //host) are not router paths, so they keep their href
// as written.
const NOT_A_PATH = /^([a-z][a-z0-9+.-]*:|\/\/)/i;

function isPlainHref(to: string): boolean {
  return to.startsWith("#") || to.startsWith("?") || NOT_A_PATH.test(to);
}

type AppLinkProps = Omit<AnchorHTMLAttributes<HTMLAnchorElement>, "href"> & {
  to: string;
  children: ReactNode;
};

// Every path is a router link: client-side, with the page cross-fade. A path React does not serve shows the router's
// NotFound screen.
export function AppLink({ to, className, children, ...rest }: AppLinkProps) {
  if (isPlainHref(to)) {
    return (
      <a {...rest} href={to} className={className}>
        {children}
      </a>
    );
  }
  return (
    <TLink
      {...rest}
      to={to}
      className={className}
      aria-current={rest["aria-current"] === "page" ? "page" : undefined}
    >
      {children}
    </TLink>
  );
}
