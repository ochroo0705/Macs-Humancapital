import { useEffect } from "react";
import { Navigate } from "react-router";
import { isPorted } from "../lib/ported";
import { useMeta } from "../shell/useMeta";
import { NotFound } from "./ErrorPage";

// The `/` route. A signed-in user lands on the page their account says (meta.user.landing), a React path. A ported
// landing is a client-side redirect. An unported one is not a page this app serves: it is reported and the React
// NotFound screen shows, never a full page load into Django.
export function Landing() {
  const { data } = useMeta();
  const landing = data?.user?.landing;
  const ported = landing !== undefined && isPorted(landing);

  useEffect(() => {
    if (landing === undefined || ported) return;
    console.error("Unexpected landing path, not a React route:", landing);
  }, [landing, ported]);

  if (landing === undefined) return null;
  if (ported) return <Navigate to={landing} replace />;
  return <NotFound />;
}
