import { useEffect } from "react";
import { useNavigate } from "react-router";
import { wrongStepOf, type ImportFailure } from "../../api/staffImport";

// The upload page's address, where an unreadable file sends the user back with the line (Django shows it there too).
export const UPLOAD_PATH = "/employees/import/";
export const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";

// The line of a 409 unreadable answer (preview, result or run), or null for any other error.
export function unreadableLine(error: unknown): string | null {
  const failure = error as Partial<ImportFailure> | null;
  if (!failure || failure.status !== 409 || failure.code !== "unreadable") return null;
  return failure.detail ?? "";
}

// True when the step page itself sends the user elsewhere (a wrong step or an unreadable file), so no load line is shown.
export function sendsAway(error: unknown): boolean {
  return wrongStepOf(error) !== null || unreadableLine(error) !== null;
}

// An unreadable file goes back to the upload page with the server's line in router state; the upload page shows it once.
export function useUnreadableBack(error: unknown): void {
  const navigate = useNavigate();
  const line = unreadableLine(error);
  useEffect(() => {
    if (line !== null) navigate(UPLOAD_PATH, { replace: true, state: { notice: line } });
  }, [line, navigate]);
}

// A refused request shows the server's Mongolian line (formErrors[0]); the English message is never shown.
export function refusalLine(error: unknown): string {
  return (error as Partial<ImportFailure> | null)?.formErrors?.[0] ?? LOAD_FAILED;
}
