import type { ReactNode } from "react";

// The «Холбоос шалгах» button of the assistant settings page and its status line. The button only asks the provider;
// nothing is saved here. The line is a live region, so the answer is read out once it arrives.

export interface ConnectionTestProps {
  pending: boolean;
  line: string | null;
  onTest: () => void;
}

const BUTTON =
  "min-h-11 rounded-lg border border-slate-300 bg-surface px-4 text-sm text-slate-800 hover:bg-slate-50 focus-visible:ring-2 focus-visible:ring-violet-600 disabled:opacity-60";

export function ConnectionTest({ pending, line, onTest }: ConnectionTestProps): ReactNode {
  return (
    <div className="space-y-2">
      <button type="button" disabled={pending} onClick={onTest} className={BUTTON}>
        Холбоос шалгах
      </button>
      <p role="status" className="min-h-5 text-sm text-slate-700">
        {line ?? ""}
      </p>
    </div>
  );
}
