import { Navigate } from "react-router";
import { useMeta } from "../shell/useMeta";

// The `/` route. A signed-in user lands on the page their account says (meta.user.landing), a React path, through a
// client-side redirect. An unknown path shows the router's NotFound screen.
export function Landing() {
  const { data } = useMeta();
  const landing = data?.user?.landing;

  if (landing === undefined) return null;
  return <Navigate to={landing} replace />;
}
