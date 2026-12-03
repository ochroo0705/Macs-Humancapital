// The four end pages of the public self-form. Text and classes copied from employees/selfform/{done,closed,not_found}.html.
// Django gives the too-many page the same title as not-found, so it does here too.
import { useEffect, useRef } from "react";

export type ResultKind = "done" | "closed" | "notFound" | "tooMany";

const TITLE: Record<ResultKind, string> = {
  done: "Баярлалаа",
  closed: "Холбоос хаагдсан",
  notFound: "Холбоос олдсонгүй",
  tooMany: "Холбоос олдсонгүй",
};

export function ResultPage({ kind }: { kind: ResultKind }) {
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    document.title = TITLE[kind];
    heading.current?.focus();
  }, [kind]);

  return (
    <main className="mx-auto max-w-2xl px-4 py-6">
      {kind === "done" && (
        <>
          <h1 ref={heading} tabIndex={-1} className="text-xl font-semibold">
            Баярлалаа
          </h1>
          <p className="mt-3 text-sm text-slate-700">
            Таны мэдээллийг хүлээн авлаа. HR хэлтэс шалгана. Шаардлагатай бол тантай холбогдоно.
          </p>
          <p className="mt-3 text-sm text-slate-700">Энэ хуудсыг хаж болно.</p>
        </>
      )}
      {kind === "closed" && (
        <>
          <h1 ref={heading} tabIndex={-1} className="text-xl font-semibold">
            Энэ холбоос хаагдсан байна
          </h1>
          <p className="mt-3 text-sm text-slate-700">
            Холбоосын хугацаа дууссан, мэдээллээ аль хэдийн илгээсэн, эсвэл холбоосыг хүчингүй болгосон байна.
          </p>
          <p className="mt-3 text-sm text-slate-700">Асуух зүйл байвал HR хэлтэст хандана уу.</p>
        </>
      )}
      {kind === "notFound" && (
        <>
          <h1 ref={heading} tabIndex={-1} className="text-xl font-semibold">
            Холбоос олдсонгүй
          </h1>
          <p className="mt-3 text-sm text-slate-700">
            Холбоосоо дахин шалгана уу. Асуух зүйл байвал HR хэлтэст хандана уу.
          </p>
        </>
      )}
      {kind === "tooMany" && (
        <>
          <h1 ref={heading} tabIndex={-1} className="text-xl font-semibold">
            Хэт олон оролдлого хийлээ
          </h1>
          <p className="mt-3 text-sm text-slate-700">Хэсэг хугацааны дараа дахин оролдоно уу.</p>
        </>
      )}
    </main>
  );
}
