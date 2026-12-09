import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { EventModal } from "./EventModal";
import { HrPopup, type HrPopupTarget } from "./HrPopup";
import { LeaveFormModal } from "../leave/LeaveFormModal";
import { OrderDetailModal, type OrderDetailOpeners } from "./OrderDetailModal";
import { OrderHistoryModal } from "./OrderHistoryModal";
import { OrderSignModal } from "./OrderSignModal";

// The one place on the employee page that renders the pop-ups of the events and the orders: the event form (EventModal),
// the generic pop-up for the order edit, the order upload, the order cancel and the event cancel (HrPopup), the order
// history (OrderHistoryModal), the order detail (OrderDetailModal), the order signing (OrderSignModal) and the leave add
// form (LeaveFormModal, opened for this employee). A row or a
// menu item asks the hook for an opener; the provider holds which pop-up is open.
//
// Contract, for every pop-up here:
// - Each open gets a new `serial` (a counter that only grows) and the pop-up is rendered with `key={serial}`, so each
//   open REMOUNTS it: nothing typed, no `inFlight` guard and no fetched form carries over from the last open. EventModal
//   needs this: its in-flight guard stays set after a successful save.
// - Closing only sets `open` to false and keeps the pop-up mounted, so the Modal plays its exit. The next open remounts.
// - At most one pop-up is open at a time: while one is open, another opener does nothing (no focus trap in Modal, so the
//   open pop-up must not be replaced under the user's typing). A closed pop-up may be replaced by the next open.
// - The one exception is the order detail: its action buttons (edit, upload, cancel order, cancel event, sign) open their
//   pop-up ON TOP of it, and the detail stays open underneath; closing the action pop-up shows the detail again. Another
//   order's detail REPLACES it (navigation). Both are allowed only when the call comes from the topmost open detail itself
//   (its serial), so a late call from an older detail cannot open or replace anything.
// The close is matched to its serial, so a late close of an older pop-up cannot close a newer one.
// This is the same pattern as useCorrectionPopup (CorrectionModal.tsx); it is kept as one provider, so each page mounts
// the pop-ups once. The `pk` prop is the default employee. Every pick carries its own pk, and an opener may pass another
// employee's pk as its second argument (the register page opens pop-ups for any employee). The provider decides no rule.

type PopupPick = (
  | { kind: "event"; type: string }
  | { kind: "hr"; target: HrPopupTarget }
  | { kind: "history"; orderId: number }
  | { kind: "detail"; orderId: number }
  | { kind: "sign"; orderId: number }
  | { kind: "leave"; canSettings: boolean }
) & { pk: number };

type Popup = { pick: PopupPick; serial: number; open: boolean };

export type EmployeePopupsApi = {
  openEvent: (type: string, employeePk?: number) => void;
  openEventCancel: (eventId: number, employeePk?: number) => void;
  openOrderEdit: (orderId: number, employeePk?: number) => void;
  openOrderUpload: (orderId: number, employeePk?: number) => void;
  openOrderHistory: (orderId: number, employeePk?: number) => void;
  openOrderDetail: (orderId: number, employeePk?: number) => void;
  openOrderCancel: (orderId: number, employeePk?: number) => void;
  openOrderSign: (orderId: number, employeePk?: number) => void;
  openLeaveAdd: (employeePk?: number, canSettings?: boolean) => void;
};

const EmployeePopupsContext = createContext<EmployeePopupsApi | null>(null);

export function EmployeePopups({ pk, children }: { pk?: number; children: ReactNode }) {
  // The mounted pop-ups, bottom first. Usually one; an order detail with an action pop-up on top of it makes two.
  const [popups, setPopups] = useState<Popup[]>([]);

  // A new open takes the next serial. The serial is read from the newest pop-up, which is never cleared, so it only grows.
  // While a pop-up is open, another opener is ignored: Modal has no focus trap, so Tab can reach a menu button behind it,
  // and replacing the open pop-up would unmount it and lose what was typed. Closed pop-ups (still mounted for their exit)
  // are dropped by the next open. The one exception: `from` is the serial of the TOP open order detail that asks. Its
  // action pop-ups (edit, upload, cancel, sign) open ON TOP of it, so the detail stays visible underneath; another
  // order's detail replaces it, as that is navigation, not an action.
  const show = useCallback((pick: PopupPick, from?: number) => {
    setPopups((prev) => {
      const nextSerial = Math.max(0, ...prev.map((p) => p.serial)) + 1;
      const next: Popup = { pick, serial: nextSerial, open: true };
      const open = prev.filter((p) => p.open);
      if (open.length === 0) return [next];
      const top = open[open.length - 1];
      if (from === undefined || top.serial !== from || top.pick.kind !== "detail") return prev;
      if (pick.kind === "detail") return [...open.filter((p) => p.serial !== from), next];
      return [...open, next];
    });
  }, []);
  const close = useCallback((serial: number) => {
    setPopups((prev) => prev.map((p) => (p.serial === serial ? { ...p, open: false } : p)));
  }, []);

  // The openers the order detail gets. Each one replaces that detail (matched by its serial). The replacement is for the
  // SHOWN detail's employee (`detailPk`), so a detail of another employee opens that employee's pop-ups. A row of
  // another order passes the employee the detail shows (`employeePk`).
  const detailActions = (serial: number, detailPk: number): OrderDetailOpeners => ({
    openOrder: (orderId, employeePk) => show({ kind: "detail", orderId, pk: employeePk }, serial),
    edit: (orderId) => show({ kind: "hr", target: { kind: "order-edit", orderId }, pk: detailPk }, serial),
    upload: (orderId) => show({ kind: "hr", target: { kind: "order-upload", orderId }, pk: detailPk }, serial),
    cancelOrder: (orderId) => show({ kind: "hr", target: { kind: "order-cancel", orderId }, pk: detailPk }, serial),
    cancelEvent: (eventId) => show({ kind: "hr", target: { kind: "event-cancel", eventId }, pk: detailPk }, serial),
    sign: (orderId) => show({ kind: "sign", orderId, pk: detailPk }, serial),
  });

  const api = useMemo<EmployeePopupsApi>(() => {
    // The employee an opener acts for: its own argument, else the provider's default. With neither, the call is a bug.
    const pkOf = (employeePk?: number): number => {
      const found = employeePk ?? pk;
      if (found === undefined) throw new Error("EmployeePopups needs a pk.");
      return found;
    };
    return {
      openEvent: (type, employeePk) => show({ kind: "event", type, pk: pkOf(employeePk) }),
      openEventCancel: (eventId, employeePk) =>
        show({ kind: "hr", target: { kind: "event-cancel", eventId }, pk: pkOf(employeePk) }),
      openOrderEdit: (orderId, employeePk) =>
        show({ kind: "hr", target: { kind: "order-edit", orderId }, pk: pkOf(employeePk) }),
      openOrderUpload: (orderId, employeePk) =>
        show({ kind: "hr", target: { kind: "order-upload", orderId }, pk: pkOf(employeePk) }),
      openOrderHistory: (orderId, employeePk) => show({ kind: "history", orderId, pk: pkOf(employeePk) }),
      openOrderDetail: (orderId, employeePk) => show({ kind: "detail", orderId, pk: pkOf(employeePk) }),
      openOrderCancel: (orderId, employeePk) =>
        show({ kind: "hr", target: { kind: "order-cancel", orderId }, pk: pkOf(employeePk) }),
      openOrderSign: (orderId, employeePk) => show({ kind: "sign", orderId, pk: pkOf(employeePk) }),
      openLeaveAdd: (employeePk, canSettings = false) => show({ kind: "leave", canSettings, pk: pkOf(employeePk) }),
    };
  }, [show, pk]);

  const modals: ReactNode[] = popups.map(({ pick, serial, open }) => {
    const onClose = () => close(serial);
    let modal: ReactNode;
    if (pick.kind === "event") {
      modal = <EventModal key={serial} pk={pick.pk} type={pick.type} open={open} onClose={onClose} />;
    } else if (pick.kind === "hr") {
      modal = <HrPopup key={serial} pk={pick.pk} target={pick.target} open={open} onClose={onClose} />;
    } else if (pick.kind === "detail") {
      modal = (
        <OrderDetailModal
          key={serial}
          pk={pick.pk}
          orderId={pick.orderId}
          open={open}
          onClose={onClose}
          actions={detailActions(serial, pick.pk)}
        />
      );
    } else if (pick.kind === "sign") {
      modal = <OrderSignModal key={serial} pk={pick.pk} orderId={pick.orderId} open={open} onClose={onClose} />;
    } else if (pick.kind === "leave") {
      // LeaveFormModal has no open prop: it is mounted only while open (a closed one is gone, with no exit animation).
      modal = open ? (
        <LeaveFormModal
          key={serial}
          mode={{ kind: "add", employee: pick.pk }}
          canSettings={pick.canSettings}
          onClose={onClose}
        />
      ) : null;
    } else {
      modal = <OrderHistoryModal key={serial} pk={pick.pk} orderId={pick.orderId} open={open} onClose={onClose} />;
    }
    return modal;
  });

  return (
    <EmployeePopupsContext.Provider value={api}>
      {children}
      {modals}
    </EmployeePopupsContext.Provider>
  );
}

// The openers of the page's pop-ups. Outside EmployeePopups there is nothing to open, so it throws.
export function useEmployeePopups(): EmployeePopupsApi {
  const api = useContext(EmployeePopupsContext);
  if (!api) throw new Error("useEmployeePopups must be used inside <EmployeePopups>.");
  return api;
}
