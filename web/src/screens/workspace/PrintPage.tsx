import { useEffect, useRef } from "react";
import { useLocation, useParams } from "react-router";
import { useSavedPrint, useWorkspacePrint, type WorkspacePrintOut } from "../../api/assistantWorkspace";
import "./print.css";

// The printable page of a workspace tab ("ws") or a saved table ("saved") (Django's ws_print.html). It is a route outside
// AppShell, like the Django page is standalone. The address is the table's own (filters, sort, columns, group), sent as
// given; the page is one query, so it is never refetched by itself (see useWorkspacePrint).
const FAILED = "Татаж чадсангүй. Дахин оролдоно уу.";
const EMPTY = "Олдсонгүй";

// The text of a refused answer: the 409 line the API sent (the Mongolian reason), else the short message.
function failureText(error: unknown): string {
  const text = (error as { text?: unknown } | null)?.text;
  return typeof text === "string" && text !== "" ? text : FAILED;
}

type PrintQuery = {
  data: WorkspacePrintOut | undefined;
  error: unknown;
  isError: boolean;
};

// The page as it is drawn from one query's answer. The browser's print dialog opens once, when the rows are here.
function PrintView({ query }: { query: PrintQuery }) {
  const { data, error, isError } = query;
  const printed = useRef(false);

  // The title is the document title while the page is open; the previous one comes back when it goes (Django's <title>).
  const title = data?.title;
  useEffect(() => {
    if (title === undefined) return;
    const previous = document.title;
    document.title = title;
    return () => {
      document.title = previous;
    };
  }, [title]);

  // Once per page: StrictMode runs effects twice, and the ref keeps the second run from printing again.
  useEffect(() => {
    if (!data || printed.current) return;
    printed.current = true;
    window.print();
  }, [data]);

  return (
    <div className="ws-print">
      <style>{"@page { size: A4 landscape; margin: 12mm; }"}</style>
      <div className="noprint">
        {/* No print before the rows are here: the print would be empty. */}
        <button type="button" disabled={!data} onClick={() => window.print()}>
          Хэвлэх
        </button>
      </div>
      {isError ? <p role="alert">{failureText(error)}</p> : null}
      {data ? (
        <>
          <div className="top">
            <div />
            <div>{data.today}</div>
          </div>
          <h1>{data.title}</h1>
          <div className="filters">
            {data.lines.map((line, index) => (
              <div key={index}>{line}</div>
            ))}
          </div>
          {data.cut ? <p className="note">{`Эхний ${data.count} мөр.`}</p> : null}
          <table>
            <thead>
              <tr>
                {data.headers.map((name, index) => (
                  <th key={index}>{name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.rows.length === 0 ? (
                <tr>
                  <td colSpan={data.headers.length}>{EMPTY}</td>
                </tr>
              ) : (
                data.rows.map((row, rowIndex) => (
                  <tr key={rowIndex}>
                    {row.map((cell, index) => (
                      <td key={index} className={cell.numeric ? "text-right" : undefined}>
                        {cell.text}
                      </td>
                    ))}
                  </tr>
                ))
              )}
            </tbody>
          </table>
          <p className="total">{`Нийт: ${data.count}`}</p>
        </>
      ) : null}
    </div>
  );
}

// The tab's print page: the tab's id is the :pk of the route.
function WorkspacePrint({ id, search }: { id: number; search: string }) {
  const query = useWorkspacePrint(id, search);
  return <PrintView query={query} />;
}

// The saved table's print page: the table's id is the :pk of the route.
function SavedPrint({ id, search }: { id: number; search: string }) {
  const query = useSavedPrint(id, search);
  return <PrintView query={query} />;
}

export function PrintPage({ kind }: { kind: "ws" | "saved" }) {
  const { pk = "" } = useParams();
  const { search } = useLocation();
  const id = Number(pk);
  // A non-numeric id is never sent: the page shows the failure line and makes no request.
  if (!/^\d+$/.test(pk)) return <p role="alert">{FAILED}</p>;
  return kind === "ws" ? <WorkspacePrint id={id} search={search} /> : <SavedPrint id={id} search={search} />;
}
