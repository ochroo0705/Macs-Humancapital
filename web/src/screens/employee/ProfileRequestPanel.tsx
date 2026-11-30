import { useRef, useState } from "react";
import { useDecideProfileRequest, useProfileRequest, useWithdrawProfileRequest } from "../../api/profileRequest";
import { confirm } from "../../widgets/confirm";
import { BOXED } from "../../widgets/FormFields";
import { Modal } from "../../widgets/Modal";
import { SAVE_FAILED_TEXT } from "./PageForm";

// The waiting profile change of an employee (the owner's edit of a sensitive field, UI_RULES §7d and §6). HR sees the old
// and new values with «Батлах» and «Татгалзах»; the owner sees that the request waits for HR, with «Буцаах». Nothing is
// drawn while the request loads, fails, or is not open, and the server decides who may see it: a 403 or 404 draws
// nothing. A refusal from the server shows as a red line in the card, never as a second pop-up.

const REASON_MAX = 200;
const TITLE = "Ажилтны өөрчлөлтийн хүсэлт";
const REJECT_TITLE = "Татгалзах шалтгаан";
const OWNER_TITLE = "Таны хүсэлт HR-д хүлээгдэж байна";
const WITHDRAW_QUESTION = "Хүсэлтээ буцаах уу?";
const EMPTY_OLD = "—";

// The reject pop-up: a required reason (max 200). «Татгалзах» stays disabled while the reason is blank.
function RejectPopup({
  pending,
  onClose,
  onSend,
}: {
  pending: boolean;
  onClose: () => void;
  onSend: (note: string) => void;
}) {
  const [note, setNote] = useState("");
  const trimmed = note.trim();
  return (
    <Modal open onClose={onClose} dirty={note !== ""} title={REJECT_TITLE} titleClass="mb-2 text-lg font-semibold" width="max-w-md" noAnim>
      <form
        noValidate
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          if (trimmed !== "" && !pending) onSend(trimmed);
        }}
      >
        <label className="block text-sm">
          {"Татгалзсан шалтгаан *"}
          <textarea
            name="note"
            rows={2}
            required
            maxLength={REASON_MAX}
            autoFocus
            value={note}
            // The cap holds even where maxLength is not enforced (a pasted or programmatic value).
            onChange={(event) => setNote(event.target.value.slice(0, REASON_MAX))}
            className={BOXED}
          />
        </label>
        <p className="text-xs text-slate-500">Шалтгаан ажилтны бүртгэлд хадгалагдана.</p>
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={onClose} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">
            Болих
          </button>
          <button
            type="submit"
            disabled={trimmed === "" || pending}
            className="rounded-lg bg-red-600 px-4 py-2 text-sm text-white hover:bg-red-700"
          >
            Татгалзах
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function ProfileRequestPanel({ pk, canManage }: { pk: number; canManage: boolean }) {
  const request = useProfileRequest(pk);
  const { approve, reject } = useDecideProfileRequest(pk);
  const withdraw = useWithdrawProfileRequest(pk);
  const [message, setMessage] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState(false);
  // True while the withdraw question is open; «Буцаах» stays disabled meanwhile.
  const [asking, setAsking] = useState(false);
  // In-flight marks as refs: a second click in the same tick sends nothing (isPending may lag one render).
  const approving = useRef(false);
  const rejectingSending = useRef(false);
  const withdrawing = useRef(false);

  const data = request.data;
  if (!data || !data.open) return null;

  // A refused answer shows its message; a failed call shows the general save text.
  const showResult = (ok: boolean, text: string) => setMessage(ok ? null : text);

  const onApprove = () => {
    if (approving.current) return;
    approving.current = true;
    approve.mutate(undefined, {
      onSuccess: (result) => showResult(result.ok, result.message),
      onError: () => setMessage(SAVE_FAILED_TEXT),
      onSettled: () => {
        approving.current = false;
      },
    });
  };

  const onReject = (note: string) => {
    if (rejectingSending.current) return;
    rejectingSending.current = true;
    reject.mutate(note, {
      onSuccess: (result) => {
        setRejecting(false);
        showResult(result.ok, result.message);
      },
      onError: () => {
        setRejecting(false);
        setMessage(SAVE_FAILED_TEXT);
      },
      onSettled: () => {
        rejectingSending.current = false;
      },
    });
  };

  // Asks first with the in-app dialog; a refusal shows as a red line in the card.
  const askWithdraw = async () => {
    if (withdrawing.current || asking) return;
    setAsking(true);
    const ok = await confirm(WITHDRAW_QUESTION);
    setAsking(false);
    if (!ok) return;
    withdrawing.current = true;
    withdraw.mutate(undefined, {
      onSuccess: (result) => showResult(result.ok, result.message),
      onError: () => setMessage(SAVE_FAILED_TEXT),
      onSettled: () => {
        withdrawing.current = false;
      },
    });
  };

  const items = (
    <ul className="mt-3 divide-y divide-slate-100 text-sm">
      {data.items.map((item) => (
        <li key={item.name} className="py-2">
          <div className="text-slate-500">{item.label}</div>
          <div className="text-slate-900">
            {`${item.old === "" ? EMPTY_OLD : item.old} → ${item.new}`}
          </div>
        </li>
      ))}
    </ul>
  );

  const alert = message ? (
    <p role="alert" className="mt-2 text-sm text-red-700">
      {message}
    </p>
  ) : null;

  if (canManage) {
    return (
      <section className="mb-6 rounded-xl border border-slate-200 bg-surface p-4">
        <h2 className="font-semibold text-slate-900">{TITLE}</h2>
        <p className="mt-1 text-xs text-slate-500">{`${data.requester} · ${data.created}`}</p>
        {items}
        <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
          <button
            type="button"
            onClick={() => setRejecting(true)}
            disabled={reject.isPending}
            className="rounded px-2 py-1 text-sm text-red-600 hover:bg-red-50"
          >
            Татгалзах
          </button>
          <button
            type="button"
            onClick={onApprove}
            disabled={approve.isPending}
            className="rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700"
          >
            Батлах
          </button>
        </div>
        {alert}
        {rejecting ? (
          <RejectPopup pending={reject.isPending} onClose={() => setRejecting(false)} onSend={onReject} />
        ) : null}
      </section>
    );
  }

  return (
    <section className="mb-6 rounded-xl border border-slate-200 bg-surface p-4">
      <h2 className="font-semibold text-slate-900">{OWNER_TITLE}</h2>
      {items}
      <div className="mt-3 flex justify-end">
        <button
          type="button"
          onClick={() => void askWithdraw()}
          disabled={asking || withdraw.isPending}
          className="text-sm text-red-600 hover:underline"
        >
          Буцаах
        </button>
      </div>
      {alert}
    </section>
  );
}
