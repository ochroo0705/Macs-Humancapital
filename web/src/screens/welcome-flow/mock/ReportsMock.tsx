import { copy } from "../copy";
import { DeviceFrame } from "./DeviceFrame";
import "./mock.css";

// A static report screen: a small table by department with a total row, the download button and the file it produces.
// Everything is always present in full; the journey timeline may reveal it, never remove text. One labelled image
// (DeviceFrame), so the table needs no roles of its own. No request, no app components.
export function ReportsMock() {
  const r = copy.journey.reports;
  return (
    <DeviceFrame label={r.frame}>
      <div className="mock-reports">
        <div className="mock-reports-head">
          <p className="mock-reports-title">{r.title}</p>
          <span className="mock-reports-period">{r.period}</span>
        </div>
        <table className="mock-reports-table">
          <thead>
            <tr>
              {r.columns.map((column) => (
                <th key={column} scope="col">
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {r.rows.map((row, rowIndex) => (
              <tr key={row[0]} data-anim="reports-row" {...(rowIndex === 0 ? { "data-focus": "row" } : {})}>
                {row.map((cell, index) => (
                  <td key={index}>{cell}</td>
                ))}
              </tr>
            ))}
            <tr className="mock-reports-total" data-anim="reports-total">
              <td>{r.total}</td>
              <td />
              <td>{r.totalDays}</td>
            </tr>
          </tbody>
        </table>
        <div className="mock-reports-foot">
          <span className="mock-reports-btn" data-anim="reports-btn">
            {r.button}
          </span>
          <span className="mock-reports-file" data-anim="reports-file">
            <svg className="mock-reports-check" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
              <path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            {r.file} · {r.ready}
          </span>
        </div>
      </div>
    </DeviceFrame>
  );
}
