import { useEffect } from "react";
import { useAdminHome, type AdminHomeOut } from "../../api/adminPanel";
import { AppLink } from "../../lib/AppLink";
import { formatDateTime, formatDay } from "../../lib/formatDate";
import { Forbidden } from "../../routes/ErrorPage";

// The admin home at /admin-app/: the groups of models the user may see, one tile each, and the recent actions by day.
// Tiles are 44 px high at least; the grid is one column on a phone. External tiles are plain links into Django admin
// (a full page load); covered tiles go through AppLink.
const PAGE_TITLE = "Админ хэсэг";
const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const LOADING = "Ачаалж байна…";
const NO_RECENT = "Үйлдэл алга.";
const TILE_CLASS =
  "card-soft flex min-h-11 items-center justify-between gap-3 p-4 hover:border-violet-300 hover:bg-violet-50";

export function AdminHomePage() {
  const query = useAdminHome();

  // The page's title, as the other pages set it; the previous title comes back on leave.
  useEffect(() => {
    const previous = document.title;
    document.title = PAGE_TITLE + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, []);

  // A user without any admin right is refused on the first request: the forbidden screen, as the other pages.
  if (query.isError && (query.error as { status?: number } | null)?.status === 403) return <Forbidden />;

  const view: AdminHomeOut | undefined = query.data;

  return (
    <>
      <h1 className="text-xl font-semibold">{PAGE_TITLE}</h1>

      {query.isError ? (
        <p role="alert" className="mt-4 text-sm text-red-600">
          {LOAD_FAILED}
        </p>
      ) : null}

      {query.isPending ? <p className="mt-4 text-sm text-slate-500">{LOADING}</p> : null}

      {view !== undefined && (
        <>
          {view.groups.map((group) => (
            <section key={group.label} className="mt-6">
              <h2 className="text-lg font-semibold">{group.label}</h2>
              <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {group.tiles.map((tile) => {
                  const body = (
                    <>
                      <span className="font-medium">
                        {tile.label}
                        {tile.external ? (
                          <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-500">Django</span>
                        ) : null}
                      </span>
                      {tile.count !== null ? (
                        <span className="text-2xl font-semibold leading-tight">{tile.count}</span>
                      ) : null}
                    </>
                  );
                  return tile.external ? (
                    <a key={tile.url} href={tile.url} className={TILE_CLASS}>
                      {body}
                    </a>
                  ) : (
                    <AppLink key={tile.url} to={tile.url} className={TILE_CLASS}>
                      {body}
                    </AppLink>
                  );
                })}
              </div>
            </section>
          ))}

          <section className="mt-8">
            <h2 className="text-lg font-semibold">Сүүлийн үйлдлүүд</h2>
            {view.recent.length === 0 ? <p className="mt-2 text-sm text-slate-500">{NO_RECENT}</p> : null}
            {view.recent.map((day) => (
              <div key={day.day} className="mt-4">
                <h3 className="text-sm font-medium text-slate-500">{formatDay(day.day)}</h3>
                <ul className="mt-2 divide-y divide-slate-200 rounded-xl border border-slate-200 bg-surface">
                  {day.items.map((item, index) => (
                    <li key={`${item.time}-${index}`} className="flex flex-wrap gap-x-3 px-4 py-2 text-sm">
                      <span className="text-slate-500">{formatDateTime(item.time)}</span>
                      {item.url ? (
                        <AppLink to={item.url} className="text-violet-700 hover:underline">
                          {item.text}
                        </AppLink>
                      ) : (
                        <span>{item.text}</span>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </section>
        </>
      )}
    </>
  );
}
