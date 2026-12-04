import { DeviceFrame } from "./DeviceFrame";
import "./mock.css";
import { assistantMockLabels, assistantQa } from "./sampleData";

// Bar chart geometry (SVG viewBox units). Hand-drawn bars, not ECharts, so the landing page stays light.
const CHART_W = 200;
const CHART_BASE = 88;
const CHART_MAX_H = 64;
const SLOT = 48;
const BAR_W = 28;

// A static copy of the AI assistant's chat (app/assistant): the user's question in a bubble, then the answer panel
// with its table and the same data as a bar chart. Everything is always present in full; the showcase timeline may
// reveal it with clip-path, opacity and scale, never by removing text. The whole mock is one labelled image (DeviceFrame),
// so the chart needs no role of its own. No request, no app components.
export function AssistantMock() {
  const values = assistantQa.rows.map((row) => Number(row[2]));
  const top = Math.max(...values, 1);
  return (
    <DeviceFrame label={assistantMockLabels.frame}>
      <div className="mock-assistant">
        <div className="mock-assistant-turn mock-assistant-turn--user">
          <span className="mock-assistant-who">{assistantMockLabels.you}</span>
          <p data-anim="assistant-question" className="mock-assistant-bubble">
            {assistantQa.question}
          </p>
        </div>

        <div className="mock-assistant-turn">
          <div className="mock-assistant-head">
            <span className="mock-assistant-who">{assistantMockLabels.name}</span>
            {/* Shown only by the timeline, between the question and the answer; invisible and aria-hidden otherwise. */}
            <span data-anim="assistant-thinking" className="mock-assistant-thinking" aria-hidden="true">
              {assistantMockLabels.thinking}
            </span>
          </div>
          <div data-anim="assistant-answer" className="mock-assistant-answer">
            <p className="mock-assistant-caption">{assistantMockLabels.answer}</p>
            <div className="mock-assistant-body">
            <table data-anim="assistant-table" className="mock-assistant-table">
              <thead>
                <tr>
                  {assistantQa.columns.map((column) => (
                    <th key={column} scope="col">
                      {column}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {assistantQa.rows.map((row, rowIndex) => (
                  <tr key={rowIndex} data-anim="assistant-row" {...(rowIndex === 0 ? { "data-focus": "row" } : {})}>
                    {row.map((cell, cellIndex) => (
                      <td key={cellIndex}>{cell}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            <figure data-anim="assistant-chart" className="mock-assistant-chart">
              <figcaption className="mock-assistant-chart-caption">{assistantMockLabels.chartCaption}</figcaption>
              <svg viewBox={`0 0 ${CHART_W} 110`} aria-hidden="true" focusable="false">
                <line x1="4" x2={CHART_W - 4} y1={CHART_BASE} y2={CHART_BASE} className="mock-assistant-axis" />
                {assistantQa.rows.map((row, i) => {
                  const h = (values[i] / top) * CHART_MAX_H;
                  const x = 8 + i * SLOT + (SLOT - BAR_W) / 2;
                  const surname = row[0].split(" ").slice(1).join(" ");
                  return (
                    <g key={row[0]}>
                      <rect
                        data-anim="assistant-bar"
                        className="mock-assistant-bar"
                        x={x}
                        y={CHART_BASE - h}
                        width={BAR_W}
                        height={h}
                        rx="2"
                      />
                      <text x={x + BAR_W / 2} y={CHART_BASE - h - 4} textAnchor="middle" className="mock-assistant-value">
                        {values[i]}
                      </text>
                      <text x={x + BAR_W / 2} y={CHART_BASE + 14} textAnchor="middle" className="mock-assistant-label">
                        {surname}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </figure>
            </div>
          </div>
        </div>
      </div>
    </DeviceFrame>
  );
}
