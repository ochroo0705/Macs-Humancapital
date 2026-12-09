// The «Устгах» control of one saved row (drawn only where the row says can_delete). It is the confirm-without-a-pop-up
// pattern (UI_RULES 3, saved_list.html): the summary opens a panel that asks «"<name>" устгах уу?» and holds the red
// «Устгах». The click stops at the control, so the row does not open. A refusal shows its line under the control. The
// caller owns the state: `onConfirm` runs the delete, `notice` is the refusal line (or null) and `pending` disables the button.
export function ConfirmDelete({
  name,
  pending,
  notice,
  onConfirm,
}: {
  name: string;
  pending: boolean;
  notice: string | null;
  onConfirm: () => void;
}) {
  return (
    <div className="inline-block text-left">
      <details data-row-menu className="relative inline-block">
        <summary className="cursor-pointer list-none rounded px-2 py-1 text-red-600 hover:bg-red-50 max-sm:min-h-11 [&::-webkit-details-marker]:hidden">
          Устгах
        </summary>
        <div
          data-row-menu-panel
          className="absolute right-0 z-20 mt-1 grid w-56 gap-2 rounded-lg border border-slate-200 bg-surface p-3 text-left shadow-lg"
        >
          <p className="text-sm text-slate-800">{`«${name}» устгах уу?`}</p>
          <button
            type="button"
            onClick={onConfirm}
            disabled={pending}
            className="rounded-lg bg-red-600 px-4 py-2 text-sm text-white hover:bg-red-700 disabled:opacity-60 max-sm:min-h-11"
          >
            Устгах
          </button>
        </div>
      </details>
      {notice !== null ? (
        <p role="alert" className="mt-1 text-sm text-red-700">
          {notice}
        </p>
      ) : null}
    </div>
  );
}
