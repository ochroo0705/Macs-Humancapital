import type { ReactNode } from "react";
import { useAdminHome } from "../../api/adminPanel";
import { AppLink } from "../../lib/AppLink";

// The line above an admin form: a link back to the screen's own list, named as the sidebar names it («← Эрхийн бүлгүүд»).
// The name is looked up in the home answer (cached, the same one the sidebar uses); until it is there, or when the
// list is not in it, the line says «← Жагсаалт». A list page has no such line: its title is the first line.
export function AdminBack({ to }: { to: string }): ReactNode {
  const home = useAdminHome();
  const label = home.data?.groups?.flatMap((group) => group.tiles).find((tile) => tile.url === to)?.label ?? "Жагсаалт";
  return (
    <nav aria-label="Замын хэсэг" className="text-sm">
      <AppLink to={to} className="text-violet-700 hover:underline">
        ← {label}
      </AppLink>
    </nav>
  );
}
