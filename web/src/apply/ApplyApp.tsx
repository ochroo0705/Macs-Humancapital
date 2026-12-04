// The root of the public self-form page: reads the token from the path, loads the form once per mount, and shows the
// form or one of the end pages. A bad path gets not-found without any request.
import { useEffect, useRef, useState } from "react";
import { loadForm, tokenOf, type LoadResult, type SubmitResult } from "./api";
import { ApplyForm } from "./ApplyForm";
import type { ApplyPageOut } from "./formState";
import { MSG_LOAD_FAILED, MSG_LOADING, MSG_RETRY } from "./messages";
import { ResultPage, type ResultKind } from "./ResultPages";

// Also the title while loading and after a failed load (not only on the form), so the tab never shows a result title.
const FORM_TITLE = "Ажилтны мэдээллийн маягт";

type State =
  | { kind: "loading" }
  | { kind: "open"; page: ApplyPageOut }
  | { kind: "result"; result: ResultKind }
  | { kind: "failed" };

function stateOf(result: LoadResult): State {
  if (result.kind === "open") return { kind: "open", page: result.page };
  if (result.kind === "failed") return { kind: "failed" };
  return { kind: "result", result: result.kind };
}

export function ApplyApp() {
  // The link is read once: a page does not move to another link without a reload.
  const [token] = useState(() => tokenOf(window.location.pathname));
  const [state, setState] = useState<State>(() =>
    token === null ? { kind: "result", result: "notFound" } : { kind: "loading" },
  );
  // StrictMode runs effects twice: the load starts once, and a state change only lands while mounted.
  const mounted = useRef(false);
  const started = useRef(false);

  function load(value: string) {
    setState({ kind: "loading" });
    loadForm(value).then((result) => {
      if (mounted.current) setState(stateOf(result));
    });
  }

  useEffect(() => {
    mounted.current = true;
    if (!started.current && token !== null) {
      started.current = true;
      load(token);
    }
    return () => {
      mounted.current = false;
    };
    // Runs once per mount: the link is fixed for the life of the page, and load only touches refs and setState.
  }, []);

  useEffect(() => {
    if (state.kind !== "result") document.title = FORM_TITLE;
  }, [state.kind]);

  function onSubmitted(result: SubmitResult) {
    if (result.kind === "done" || result.kind === "closed" || result.kind === "notFound" || result.kind === "tooMany") {
      setState({ kind: "result", result: result.kind });
    }
  }

  if (state.kind === "result") return <ResultPage kind={state.result} />;

  if (state.kind === "open" && token !== null) {
    return <ApplyForm token={token} page={state.page} onSubmitted={onSubmitted} />;
  }

  if (state.kind === "failed") {
    return (
      <main className="mx-auto max-w-2xl px-4 py-6">
        <p className="rounded-lg bg-red-50 p-4 text-base text-red-700" role="alert">
          {MSG_LOAD_FAILED}
        </p>
        <button
          type="button"
          onClick={() => token !== null && load(token)}
          className="mt-4 min-h-11 rounded-lg border border-slate-300 bg-surface px-4 py-2 text-base font-medium hover:bg-slate-50"
        >
          {MSG_RETRY}
        </button>
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-2xl px-4 py-6">
      <p className="text-base text-slate-600" role="status">
        {MSG_LOADING}
      </p>
    </main>
  );
}
