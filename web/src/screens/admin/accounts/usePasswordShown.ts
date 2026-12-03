import { useRef, useState } from "react";
import type { useResetPassword } from "../../../api/adminAccounts";
import { confirm } from "../../../widgets/confirm";
import { SAVE_FAILED_TEXT } from "../../employee/PageForm";

// The one-time temporary password of UserFormPage (docs/UI_RULES.md §6a). It is held only in this hook's state while
// UserPasswordPanel is open: never in navigate state, the URL, the query cache, storage, document.title or a ref that
// outlives the panel. leaveTo is where «Болсон» takes the page (a saved add's new user), or null to stay (a reset).

export interface ShownPassword {
  username: string;
  password: string;
  leaveTo: string | null;
}

const RESET_TEXT =
  "Шинэ түр нууц үг үүсгэх үү? Одоогийн нууц үг ажиллахаа больж, хэрэглэгч анх нэвтрэхдээ солих шаардлагатай болно.";

interface Options {
  // The edit route's pk; undefined on the add route (the reset is refused there).
  formPk: number | undefined;
  reset: ReturnType<typeof useResetPassword>;
  setPending: (on: boolean) => void;
  setFormErrors: (messages: string[]) => void;
}

export function usePasswordShown({ formPk, reset, setPending, setFormErrors }: Options) {
  const [shown, setShown] = useState<ShownPassword | null>(null);
  // A ref, not state: the question and the request count as one in-flight click, so a second click asks nothing.
  const resetFlight = useRef(false);

  // «Түр нууц үг үүсгэх»: asks first, then one request; the panel opens on success, the general line on any failure.
  const resetPassword = async (): Promise<void> => {
    if (resetFlight.current || formPk === undefined) return;
    resetFlight.current = true;
    try {
      if (!(await confirm(RESET_TEXT))) return;
      setPending(true);
      const result = await reset.mutateAsync();
      if (result.ok) {
        setFormErrors([]);
        setShown({ username: result.username, password: result.temp_password, leaveTo: null });
        return;
      }
      setFormErrors([SAVE_FAILED_TEXT]);
    } catch {
      // A refused reset (403 included) and a failed one show the same general line, and no panel.
      setFormErrors([SAVE_FAILED_TEXT]);
    } finally {
      resetFlight.current = false;
      setPending(false);
    }
  };

  // «Болсон»: clears the password from this state and returns where the page should go next (or null to stay).
  const close = (): string | null => {
    const leaveTo = shown?.leaveTo ?? null;
    setShown(null);
    return leaveTo;
  };

  // True while a reset question or request is open; the page's Save waits for it.
  const resetBusy = (): boolean => resetFlight.current;

  return { shown, show: setShown, resetPassword, close, resetBusy };
}
