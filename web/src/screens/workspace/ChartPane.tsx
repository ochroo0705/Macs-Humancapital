import type { WorkspaceChartOut } from "../../api/assistantWorkspace";
import { ChartFigure } from "../reports/layouts/ChartLayout";

// The chart view of the table pane: port of _ws_chart.html (UI_RULES 4d). The drawing (ECharts, lazy, SVG), then the same
// numbers as a plain table for screen readers, print and copy. The drawing's failure note is ChartFigure's own, so the
// table stays when the library does not load. A status line from the server is drawn by the page, above the toggle; with
// one and no chart this pane draws nothing. Every label and number is React text.
const NO_CHART_TEXT = "Энэ үр дүнгээс график гаргах боломжгүй.";

export function ChartPane({ chart }: { chart: WorkspaceChartOut }) {
  if (chart.chart === null) {
    return chart.status_line ? null : <p className="py-6 text-center text-slate-500">{NO_CHART_TEXT}</p>;
  }
  const data = chart.chart;
  return (
    <>
      <ChartFigure chart={data} ariaLabel={`График: ${data.value_label}`} />
      <div className="ptable mt-4 overflow-x-auto">
        <table>
          <thead>
            <tr>
              <th scope="col">{chart.category}</th>
              {chart.heads.map((head, i) => (
                <th key={i} scope="col" className="text-right">
                  {head}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {chart.lines.map((line, i) => (
              <tr key={i}>
                <td>{line.label}</td>
                {line.cells.map((cell, j) => (
                  <td key={j} className="text-right tabular-nums">
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
