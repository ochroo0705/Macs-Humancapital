// Autosave of the self-form draft: one save at a time, 1500 ms after the last edit, one queued save after an edit
// made during a save. Ported from scheduleSave/saveDraft in app/static/js/selfform_apply.js. The photo and the ticks
// never reach a draft: only toAnswers(values) is sent.
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { saveDraft } from "./api";
import { toAnswers, type FormValues } from "./formState";
import { MSG_CLOSED, MSG_FAILED, MSG_SAVED, MSG_SAVING } from "./messages";

export const AUTOSAVE_DELAY = 1500;

export type AutosaveStatus = "" | "saving" | "saved" | "failed" | "closed";

export type Autosave = {
  status: AutosaveStatus;
  // The Mongolian status line for `status` ("" when there is none yet).
  text: string;
  // Sends the draft now (a step change), instead of waiting for the delay.
  flush(): void;
};

const TEXT: Record<AutosaveStatus, string> = {
  "": "",
  saving: MSG_SAVING,
  saved: MSG_SAVED,
  failed: MSG_FAILED,
  closed: MSG_CLOSED,
};

export function useAutosave({
  token,
  values,
  enabled,
}: {
  token: string;
  values: FormValues;
  enabled: boolean;
}): Autosave {
  const [status, setStatus] = useState<AutosaveStatus>("");
  // The latest token, values and enabled flag, read by a save that starts from a timer or a queued retry.
  // Written at commit time (layout effect), never during render.
  const latest = useRef({ token, values, enabled });
  useLayoutEffect(() => {
    latest.current = { token, values, enabled };
  }, [token, values, enabled]);

  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const inFlight = useRef(false);
  const queued = useRef(false);
  const closed = useRef(false);
  const mounted = useRef(false);
  // The answers last saved (or loaded), as JSON: an unchanged form sends nothing.
  const savedKey = useRef<string | null>(null);

  const clearTimer = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
  }, []);

  const send = useCallback(function run(): void {
    if (closed.current || !mounted.current || !latest.current.enabled) return;
    if (inFlight.current) {
      queued.current = true;
      return;
    }
    const { token: currentToken, values: currentValues } = latest.current;
    const answers = toAnswers(currentValues);
    const key = JSON.stringify(answers);
    if (key === savedKey.current) return;

    inFlight.current = true;
    queued.current = false;
    setStatus("saving");
    saveDraft(currentToken, answers).then((result) => {
      inFlight.current = false;
      if (!mounted.current) return;
      if (result.kind === "saved") {
        savedKey.current = key;
        setStatus("saved");
      } else if (result.kind === "closed") {
        closed.current = true;
        queued.current = false;
        clearTimer();
        setStatus("closed");
        return;
      } else {
        setStatus("failed");
      }
      if (queued.current) run();
    });
  }, [clearTimer]);

  // Every edit restarts the delay. An unchanged form schedules nothing (unless a save is running, so the edit queues).
  useEffect(() => {
    if (savedKey.current === null) savedKey.current = JSON.stringify(toAnswers(values));
    clearTimer();
    if (!enabled || closed.current) return;
    const unchanged = JSON.stringify(toAnswers(values)) === savedKey.current;
    if (unchanged && !inFlight.current) return;
    timer.current = setTimeout(() => {
      timer.current = null;
      send();
    }, AUTOSAVE_DELAY);
  }, [values, enabled, send, clearTimer]);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      clearTimer();
    };
  }, [clearTimer]);

  const flush = useCallback(() => {
    clearTimer();
    if (!latest.current.enabled) return;
    send();
  }, [clearTimer, send]);

  return { status, text: TEXT[status], flush };
}
