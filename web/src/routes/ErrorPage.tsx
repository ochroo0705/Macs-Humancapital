import { Component, type ReactNode } from "react";
import { TLink } from "../lib/viewTransition";

// The error pages (app/templates/404.html, 403.html and 500.html): a code, a Mongolian heading, one line and a way back to the
// home page. They render inside the shell (AppShell), so there is no assistant button (inventory X-07). They never
// show the exception text.

function ErrorView({ code, title, text }: { code: string; title: string; text: string }) {
  return (
    <div data-error-page className="mx-auto mt-16 max-w-md text-center">
      <p className="text-sm font-semibold text-violet-700">{code}</p>
      <h1 className="mt-2 text-xl font-semibold">{title}</h1>
      <p className="mt-3 text-sm text-slate-600">{text}</p>
      <TLink to="/" className="mt-6 inline-block rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700">
        Нүүр хуудас руу буцах
      </TLink>
    </div>
  );
}

// The catch-all route (App.tsx, path "*").
export function NotFound() {
  return (
    <ErrorView
      code="404"
      title="Хуудас олдсонгүй"
      text="Хаяг буруу байна эсвэл хуудас өөр газар шилжсэн байж магадгүй."
    />
  );
}

// The 403 view, at /forbidden (App.tsx). Screens that refuse a user keep their own refusal text.
export function Forbidden() {
  return (
    <ErrorView
      code="403"
      title="Хандах эрх байхгүй"
      text="Энэ хуудсыг үзэх эрх танд олгогдоогүй байна. Хэрэв хэрэгтэй бол системийн админд хандана уу."
    />
  );
}

// The 500 view: shown by AppErrorBoundary when a screen throws while rendering. Text copied from app/templates/500.html.
export function ServerError() {
  return (
    <ErrorView
      code="500"
      title="Системд алдаа гарлаа"
      text="Дахин оролдоно уу. Асуудал үргэлжилбэл системийн админд хандана уу."
    />
  );
}

type BoundaryProps = { resetKey: string; children: ReactNode };
type BoundaryState = { failed: boolean };

// The root error boundary (App.tsx). A render error shows ServerError instead of a blank page. It clears when the
// address changes (resetKey), so the link on ServerError goes back to a working page without a full reload.
export class AppErrorBoundary extends Component<BoundaryProps, BoundaryState> {
  state: BoundaryState = { failed: false };

  static getDerivedStateFromError(): BoundaryState {
    return { failed: true };
  }

  componentDidCatch(error: unknown): void {
    console.error(error);
  }

  componentDidUpdate(previous: BoundaryProps): void {
    if (this.state.failed && previous.resetKey !== this.props.resetKey) {
      this.setState({ failed: false });
    }
  }

  render(): ReactNode {
    return this.state.failed ? <ServerError /> : this.props.children;
  }
}
