import { useEffect, useRef, useState } from "react";
import { DeviceFrame } from "./DeviceFrame";
import "./mock.css";
import { orderFormLabels, orderRows, orderTypes, ordersMockLabels, selectedOrderIndex, type OrderRow } from "./sampleData";

// How long a new order waits "for approval" before the demo approves it, in ms.
const APPROVE_AFTER = 1300;
// The register keeps its newest rows; older ones drop off the bottom so the mock never grows.
const MAX_ROWS = 6;

interface Props {
  // true: "+ Шинэ" opens a two-field form and a new order can be made, approved and sealed. false: the frame is one
  // decorative picture (the showcase). The hero uses true.
  interactive?: boolean;
}

// A copy of the Orders register (web/src/screens/orders) with invented rows. It does not import the app's components
// and makes no request. Colours are the app's own: navy, seal red, header and selected-row greys.
export function OrdersMock({ interactive = false }: Props) {
  const [rows, setRows] = useState<OrderRow[]>(orderRows);
  const [selectedNo, setSelectedNo] = useState(orderRows[selectedOrderIndex].no);
  const [formOpen, setFormOpen] = useState(false);
  // Set by the first click: from then on the chip and seal changes ease in CSS (the scripted scene is over by then).
  const [touched, setTouched] = useState(false);
  const [person, setPerson] = useState(orderRows[0].person);
  const [type, setType] = useState<string>(orderTypes[0]);
  const [lastNo, setLastNo] = useState(Number(orderRows[orderRows.length - 1].no));
  const timers = useRef<number[]>([]);

  useEffect(() => {
    const pending = timers.current;
    return () => {
      for (const id of pending) {
        window.clearTimeout(id);
      }
    };
  }, []);

  const selected = rows.find((row) => row.no === selectedNo) ?? rows[0];
  const people = Array.from(new Set(orderRows.map((row) => row.person)));

  function createOrder() {
    const next = lastNo + 1;
    const no = String(next).padStart(4, "0");
    setLastNo(next);
    setRows((current) => [{ no, person, type, status: "pending" as const, isNew: true }, ...current].slice(0, MAX_ROWS));
    setSelectedNo(no);
    setFormOpen(false);
    // The demo "manager" approves a moment later: the chip turns green and the seal is stamped on the sheet.
    const id = window.setTimeout(() => {
      setRows((current) => current.map((row) => (row.no === no ? { ...row, status: "approved" as const } : row)));
    }, APPROVE_AFTER);
    timers.current.push(id);
  }

  const register = (
    <div className={touched ? "mock-orders mock-orders--live" : "mock-orders"}>
      <div className="mock-orders-register">
        <div className="mock-orders-head">
          <span className="mock-orders-title">{ordersMockLabels.title}</span>
          {interactive ? (
            <button
              type="button"
              className={formOpen ? "mock-orders-new mock-orders-new--button is-open" : "mock-orders-new mock-orders-new--button"}
              aria-expanded={formOpen}
              onClick={() => {
                setTouched(true);
                setFormOpen((open) => !open);
              }}
            >
              {ordersMockLabels.newButton}
            </button>
          ) : (
            <span className="mock-orders-new">{ordersMockLabels.newButton}</span>
          )}
        </div>

        {interactive && formOpen ? (
          <form
            className="mock-orders-form"
            onSubmit={(event) => {
              event.preventDefault();
              createOrder();
            }}
          >
            <label className="mock-orders-field">
              <span>{orderFormLabels.person}</span>
              <select value={person} onChange={(event) => setPerson(event.target.value)}>
                {people.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <label className="mock-orders-field">
              <span>{orderFormLabels.type}</span>
              <select value={type} onChange={(event) => setType(event.target.value)}>
                {orderTypes.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <button type="submit" className="mock-orders-new mock-orders-new--button mock-orders-submit">
              {orderFormLabels.submit}
            </button>
          </form>
        ) : null}

        <div className="mock-orders-row mock-orders-row--header">
          <span>{ordersMockLabels.head.no}</span>
          <span>{ordersMockLabels.head.person}</span>
          <span>{ordersMockLabels.head.type}</span>
          <span>{ordersMockLabels.head.status}</span>
        </div>
        {rows.map((row) => {
          const isSelected = row.no === selected.no;
          const classes = ["mock-orders-row"];
          if (isSelected) {
            classes.push("mock-orders-row--selected");
          }
          if (row.isNew) {
            classes.push("mock-orders-row--new");
          }
          // Only the row the scripted scene plays on carries the scene's hooks (the first one that is selected).
          const sceneRow = row.no === orderRows[selectedOrderIndex].no;
          return (
            <div key={row.no} data-anim="order-row" className={classes.join(" ")}>
              <span>{row.no}</span>
              <span>{row.person}</span>
              <span>{row.type}</span>
              {/* Both chips share one cell; the cell's status shows one and fades the other. The hero's scripted
                  scene drives the scene row's two chips from script until the visitor first touches the screen. */}
              <span className="mock-chip-cell" data-status={row.status}>
                <span
                  className="mock-chip mock-chip--approved"
                  data-anim={sceneRow ? "order-chip-approved" : undefined}
                  aria-hidden={row.status !== "approved"}
                >
                  {ordersMockLabels.approved}
                </span>
                <span
                  className="mock-chip mock-chip--pending"
                  data-anim={sceneRow ? "order-chip-pending" : undefined}
                  aria-hidden={row.status !== "pending"}
                >
                  {ordersMockLabels.pending}
                </span>
              </span>
            </div>
          );
        })}
      </div>

      <aside className="mock-orders-preview" data-anim="order-preview" aria-hidden="true">
        <div className="mock-orders-preview-head">
          <span>{ordersMockLabels.previewTitle}</span>
        </div>
        <div className="mock-orders-sheet">
          <span className="mock-orders-sheet-title">
            {ordersMockLabels.previewOrderPrefix} {selected.no}
          </span>
          <span className="mock-orders-line" />
          <span className="mock-orders-line mock-orders-line--short" />
          <span className="mock-orders-line" />
          <span
            className={
              selected.status === "approved" ? "mock-orders-seal" : "mock-orders-seal mock-orders-seal--waiting"
            }
            data-anim="order-seal"
          >
            ✓
          </span>
        </div>
      </aside>
    </div>
  );

  return (
    <DeviceFrame label={ordersMockLabels.frame} decorative={interactive}>
      {register}
    </DeviceFrame>
  );
}
