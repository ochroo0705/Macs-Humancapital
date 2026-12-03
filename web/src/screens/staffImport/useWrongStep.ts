import { useEffect, useRef } from "react";
import { useNavigate } from "react-router";
import { wrongStepOf } from "../../api/staffImport";

// Every step page calls this with the error of its request. A 409 wrong_step means the draft is at another step: the
// page replaces itself with that step's address, so the user never sees a blank form. Any other error does nothing.
// The same error object navigates once only, so a page that stays mounted does not loop.
export function useWrongStep(error: unknown, id: string): void {
  const navigate = useNavigate();
  const acted = useRef<unknown>(null);
  const step = wrongStepOf(error);
  useEffect(() => {
    if (step === null || error === acted.current) return;
    acted.current = error;
    void navigate(`/employees/import/${encodeURIComponent(id)}/${step}/`, { replace: true });
  }, [error, id, step, navigate]);
}
