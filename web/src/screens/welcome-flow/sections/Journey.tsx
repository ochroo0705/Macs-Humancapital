import { useGSAP } from "@gsap/react";
import type { ReactNode } from "react";
import { useRef } from "react";
import { copy } from "../copy";
import { AssistantMock } from "../mock/AssistantMock";
import { ReportsMock } from "../mock/ReportsMock";
import { ScrollTrigger, canAnimate, gsap, registerGsap } from "../motion";
import "./journey.css";
import { ApproveCard, CalendarCard, OrderCard, RequestCard, TemplateCard } from "./JourneyCards";

// One long story: a single working day of one leave request. Seven stations sit on one rail (request, approval, leave record,
// calendar, the Word order, the assistant at midday, the report in the evening). While the page scrolls, the camera pans along the rail at
// a steady pace, Б. Саруул's chip stays at one point on screen and the rail fills behind it, and the clock counts the
// day by where the chip is. Each station's own motion plays by how near the chip is to it, so everything is a plain
// function of the scroll position: no triggers, no snapping, and scrolling back runs it all backwards.
// Static by default (phones, short screens, reduced motion): the stations stack, each in its finished state, no clock.
const STATIONS = copy.journey.stations;
const MOCKS: Record<string, ReactNode> = {
  request: <RequestCard />,
  approve: <ApproveCard />,
  order: <OrderCard />,
  calendar: <CalendarCard />,
  template: <TemplateCard />,
  assistant: <AssistantMock />,
  report: <ReportsMock />,
};

const PINNED_CLASS = "w-journey--pinned";
const PINNED_QUERY = "(min-width: 960px) and (min-height: 700px) and (prefers-reduced-motion: no-preference)";
// Where on the stage, across, the chip stays while the rail moves.
const FOCUS = 0.34;
// How many pixels of page scroll one pixel of rail travel costs: higher is slower and longer.
const SCROLL_PER_PX = 1.6;
// The first HOLD of the scroll keeps the chip on the first station and plays that station's motion by the scroll, so a fast
// scroller still sees the request being built. The track is longer by the same share, so the chip's speed afterwards is unchanged.
const HOLD = 0.12;
// How far behind the scroll the journey trails: low enough that a fast flick does not look skipped (was 1).
const SCRUB_LAG = 0.6;
// The entrance follows the scroll too, from the section's top edge entering the screen until it pins.
const INTRO_START = "top 85%";
// A station's motion runs from ANIM_LEAD card widths before the chip reaches its centre, over ANIM_SPAN card widths.
// Raised so the stations ahead stay readable and their motion starts earlier (was 0.75 / 0.85 / 0.38 / 0.6).
const ANIM_LEAD = 1.0;
const ANIM_SPAN = 0.9;
const DIM_AHEAD = 0.6;
const DIM_BEHIND = 0.7;
const SLIP_WIDTH = 30;
const ATTENTION_FOCUS = "#fdf0ee";

const clamp = (v: number, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, v));
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const smooth = (t: number) => t * t * (3 - 2 * t);

function formatTime(minutes: number): string {
  const total = Math.round(minutes);
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

function within(root: ParentNode, selector: string): HTMLElement[] {
  return Array.from(root.querySelectorAll<HTMLElement>(selector));
}

// Each station's motion is a paused timeline one unit long. The scroll sets its progress, so it plays as the chip
// arrives and finishes as the chip passes. Every one starts from a hidden state set just before it is built.
type Builder = (station: HTMLElement) => gsap.core.Timeline;

function make(): gsap.core.Timeline {
  return gsap.timeline({ paused: true, defaults: { ease: "power3.out" } });
}

// Pads the timeline to exactly one unit, so progress 1 is the finished screen.
function done(tl: gsap.core.Timeline): gsap.core.Timeline {
  return tl.to({}, { duration: 0.0001 }, 1);
}

function press(tl: gsap.core.Timeline, button: HTMLElement[], label: HTMLElement[], finished: HTMLElement[], at: number) {
  tl.to(button, { scale: 0.92, duration: 0.07 }, at)
    .to(button, { scale: 1, duration: 0.16, ease: "back.out(3)" }, at + 0.07)
    .to(label, { opacity: 0, duration: 0.08 }, at + 0.07)
    .to(finished, { opacity: 1, duration: 0.08 }, at + 0.08);
}

const BUILDERS: Record<string, Builder> = {
  request: (el) => {
    const rows = within(el, '[data-anim="req-row"]');
    const btn = within(el, '[data-anim="req-btn"]');
    const label = within(el, '[data-anim="req-label"]');
    const sent = within(el, '[data-anim="req-done"]');
    gsap.set(rows, { opacity: 0, y: 6 });
    gsap.set(btn, { scale: 1 });
    gsap.set(label, { opacity: 1 });
    gsap.set(sent, { opacity: 0 });
    const tl = make().to(rows, { opacity: 1, y: 0, duration: 0.25, stagger: 0.1 }, 0.05);
    press(tl, btn, label, sent, 0.55);
    return done(tl);
  },
  approve: (el) => {
    const person = within(el, '[data-anim="appr-row"]');
    const btn = within(el, '[data-anim="appr-btn"]');
    const label = within(el, '[data-anim="appr-label"]');
    const approved = within(el, '[data-anim="appr-done"]');
    gsap.set(person, { opacity: 0, y: 6 });
    gsap.set(btn, { scale: 1 });
    gsap.set(label, { opacity: 1 });
    gsap.set(approved, { opacity: 0 });
    const tl = make().to(person, { opacity: 1, y: 0, duration: 0.25 }, 0.05);
    press(tl, btn, label, approved, 0.5);
    return done(tl);
  },
  order: (el) => {
    const lines = within(el, '[data-anim="order-line"]');
    const seal = within(el, '[data-anim="order-seal"]');
    const balance = within(el, '[data-anim="order-balance"]');
    const count = { v: copy.journey.cards.order.balanceBefore };
    const showCount = () => balance.forEach((b) => (b.textContent = String(Math.round(count.v))));
    showCount();
    gsap.set(lines, { scaleX: 0, transformOrigin: "0 50%" });
    gsap.set(seal, { opacity: 0, scale: 1.9, rotate: -14 });
    return done(
      make()
        .to(count, { v: copy.journey.cards.order.balanceAfter, duration: 0.3, ease: "none", onUpdate: showCount }, 0.15)
        .to(balance, { scale: 1.3, duration: 0.08, ease: "power2.out" }, 0.42)
        .to(balance, { scale: 1, duration: 0.18, ease: "power2.inOut" }, 0.5)
        .to(lines, { scaleX: 1, duration: 0.3, stagger: 0.12 }, 0.05)
        .to(seal, { opacity: 1, scale: 1, rotate: 0, duration: 0.3, ease: "back.out(2.4)" }, 0.55),
    );
  },
  template: (el) => {
    const rows = within(el, '[data-anim="tpl-row"]');
    const stamp = within(el, '[data-anim="tpl-stamp"]');
    const sheet = within(el, '[data-anim="tpl-sheet"]');
    gsap.set(sheet, { y: 28, opacity: 0 });
    gsap.set(rows, { clipPath: "inset(0 100% 0 0)" });
    gsap.set(stamp, { opacity: 0, scale: 1.8, rotate: -12 });
    return done(
      make()
        .to(sheet, { y: 0, opacity: 1, duration: 0.25 }, 0)
        .to(rows, { clipPath: "inset(0 0% 0 0)", duration: 0.22, stagger: 0.14, ease: "steps(14)" }, 0.22)
        .to(stamp, { opacity: 1, scale: 1, rotate: -4, duration: 0.3, ease: "back.out(2.4)" }, 0.65),
    );
  },
  calendar: (el) => {
    const cells = within(el, '[data-anim="cal-cell"]');
    gsap.set(cells, { scaleX: 0, transformOrigin: "0 50%" });
    return done(make().to(cells, { scaleX: 1, duration: 0.3, stagger: 0.15 }, 0.15));
  },
  assistant: (el) => {
    const question = within(el, '[data-anim="assistant-question"]');
    const thinking = within(el, '[data-anim="assistant-thinking"]');
    const answer = within(el, '[data-anim="assistant-answer"]');
    const rows = within(el, '[data-anim="assistant-row"]');
    const chart = within(el, '[data-anim="assistant-chart"]');
    const bars = within(el, '[data-anim="assistant-bar"]');
    const focus = within(el, '[data-focus="row"] > td');
    gsap.set(question, { clipPath: "inset(0 100% 0 0)", opacity: 0 });
    gsap.set(thinking, { opacity: 0 });
    gsap.set(answer, { y: 8, opacity: 0 });
    gsap.set(rows, { opacity: 0 });
    gsap.set(chart, { opacity: 0 });
    gsap.set(bars, { scaleY: 0, transformOrigin: "50% 100%" });
    gsap.set(focus, { backgroundColor: "rgba(253, 240, 238, 0)" });
    return done(
      make()
        .to(question, { clipPath: "inset(0 0% 0 0)", opacity: 1, duration: 0.2, ease: "steps(16)" }, 0)
        .to(thinking, { opacity: 1, duration: 0.05 }, 0.24)
        .to(thinking, { opacity: 0, duration: 0.05 }, 0.46)
        .to(answer, { y: 0, opacity: 1, duration: 0.1 }, 0.5)
        .to(rows, { opacity: 1, duration: 0.1, stagger: 0.05 }, 0.56)
        .to(chart, { opacity: 1, duration: 0.08 }, 0.66)
        .to(bars, { scaleY: 1, duration: 0.2, stagger: 0.06 }, 0.7)
        .to(focus, { backgroundColor: ATTENTION_FOCUS, duration: 0.15 }, 0.8),
    );
  },
  report: (el) => {
    const rows = within(el, '[data-anim="reports-row"]');
    const total = within(el, '[data-anim="reports-total"]');
    const btn = within(el, '[data-anim="reports-btn"]');
    const file = within(el, '[data-anim="reports-file"]');
    const focus = within(el, '[data-focus="row"] > td');
    gsap.set(rows, { opacity: 0 });
    gsap.set(total, { opacity: 0 });
    gsap.set(btn, { scale: 1 });
    gsap.set(file, { opacity: 0, y: 10 });
    gsap.set(focus, { backgroundColor: "rgba(253, 240, 238, 0)" });
    return done(
      make()
        .to(rows, { opacity: 1, duration: 0.12, stagger: 0.08 }, 0)
        .to(focus, { backgroundColor: ATTENTION_FOCUS, duration: 0.15 }, 0.3)
        .to(total, { opacity: 1, duration: 0.12 }, 0.42)
        .to(btn, { scale: 0.92, duration: 0.07 }, 0.58)
        .to(btn, { scale: 1, duration: 0.16, ease: "back.out(3)" }, 0.65)
        .to(file, { opacity: 1, y: 0, duration: 0.2 }, 0.75),
    );
  },
};

export function Journey() {
  const sectionRef = useRef<HTMLElement>(null);

  useGSAP(
    () => {
      const root = sectionRef.current;
      if (!root || !canAnimate()) {
        return;
      }
      const track = root.querySelector<HTMLElement>(".w-journey-track");
      const stage = root.querySelector<HTMLElement>(".w-journey-stage");
      const strip = root.querySelector<HTMLElement>(".w-journey-strip");
      const rail = root.querySelector<HTMLElement>(".w-journey-rail");
      const railFill = root.querySelector<HTMLElement>(".w-journey-rail-fill");
      const token = root.querySelector<HTMLElement>(".w-journey-token");
      const slip = root.querySelector<HTMLElement>(".w-journey-slip");
      const clockEl = root.querySelector<HTMLElement>('[data-anim="journey-clock"]');
      const progressEl = root.querySelector<HTMLElement>('[data-anim="journey-progress"]');
      const stations = within(root, ".w-journey-station");
      if (!track || !stage || !strip || !rail || !railFill || !token || !clockEl || !progressEl || stations.length !== STATIONS.length) {
        return;
      }
      try {
        registerGsap();
      } catch {
        return;
      }

      const mm = gsap.matchMedia();
      mm.add(PINNED_QUERY, () => {
        const minutes = STATIONS.map((s) => s.minutes);
        const subs: gsap.core.Timeline[] = [];
        let centers: number[] = [];
        let widths: number[] = [];
        let travel = 1;
        let stageWidth = 1;
        let tokenWidth = 0;
        const reached: boolean[] = stations.map(() => false);
        let tween: gsap.core.Tween | undefined;
        let removeRefresh: (() => void) | undefined;
        const state = { p: 0 };
        // The entrance (clock count-up, rail drawing, chip dropping on, first card rising) plays once as the track scrolls in,
        // before the scrub starts. While it is armed the scrub must not write the clock; the first scrub step finishes it.
        let intro: gsap.core.Timeline | undefined;
        let introTrigger: ScrollTrigger | undefined;
        let introActive = false;
        const first = stations[0];
        const introCard = first.querySelector<HTMLElement>(".w-journey-card");
        const introCaption = first.querySelector<HTMLElement>(".w-journey-caption");
        const introHead = within(root, ".w-journey-intro");
        const introTargets = [clockEl, ...introHead, rail, ...(introCard ? [introCard] : []), ...(introCaption ? [introCaption] : [])];
        const clearIntroInline = () => {
          for (const el of introTargets) {
            el.style.removeProperty("opacity");
            el.style.removeProperty("transform");
            el.style.removeProperty("translate");
            el.style.removeProperty("clip-path");
          }
        };
        const everything = [strip, token, railFill, progressEl, ...(slip ? [slip] : []), ...stations];

        const setStripX = gsap.quickSetter(strip, "x", "px") as (v: number) => void;
        const setTokenX = gsap.quickSetter(token, "x", "px") as (v: number) => void;
        const setRailFill = gsap.quickSetter(railFill, "scaleX") as (v: number) => void;
        const setProgress = gsap.quickSetter(progressEl, "scaleX") as (v: number) => void;
        const setSlip = slip
          ? {
              x: gsap.quickSetter(slip, "x", "px") as (v: number) => void,
              y: gsap.quickSetter(slip, "y", "px") as (v: number) => void,
              scale: gsap.quickSetter(slip, "scale") as (v: number) => void,
              opacity: gsap.quickSetter(slip, "opacity") as (v: number) => void,
            }
          : undefined;

        // Reads the layout: where each station's centre is along the strip, how far the chip has to travel, and how
        // long the track must be for that.
        const measure = () => {
          stageWidth = stage.clientWidth;
          tokenWidth = token.offsetWidth;
          centers = stations.map((el) => el.offsetLeft + el.offsetWidth / 2);
          widths = stations.map((el) => el.offsetWidth);
          travel = Math.max(1, centers[centers.length - 1] - centers[0]);
          rail.style.left = `${centers[0]}px`;
          rail.style.width = `${travel}px`;
          track.style.setProperty("--journey-length", `${Math.round((travel * SCROLL_PER_PX) / (1 - HOLD))}px`);
        };

        // The chip's place on the rail for progress p, and everything that follows from it.
        const render = (p: number) => {
          if (!centers.length) {
            return;
          }
          // The chip waits on the first station for the first HOLD of the scroll, then travels the rail.
          const c = clamp((p - HOLD) / (1 - HOLD));
          const focusX = stageWidth * FOCUS;
          const f = centers[0] + c * travel;
          setStripX(focusX - f);
          setTokenX(f - tokenWidth / 2);
          setRailFill(c);
          setProgress(p);

          // The request slip: lifted off the request once it is sent, it rides behind the chip to the approver and
          // drops toward the approver's card as the chip arrives. Before and after that stretch it is not there.
          if (setSlip) {
            const from = centers[0] + widths[0] * 0.25;
            const to = centers[1] - widths[1] * 0.02;
            const u = clamp((f - from) / (to - from));
            const visible = u > 0 && u < 1;
            const land = smooth(clamp((u - 0.78) / 0.22));
            setSlip.x(f - SLIP_WIDTH / 2 - 74);
            setSlip.y(lerp(0, 70, land));
            setSlip.scale(lerp(1, 0.55, land));
            setSlip.opacity(visible ? Math.min(clamp(u / 0.1), clamp((1 - u) / 0.18)) : 0);
          }

          // The clock: the stations' times, joined by a smooth step so it rests on each time while its card is here.
          let m: number = minutes[minutes.length - 1];
          if (f <= centers[0]) {
            m = minutes[0];
          } else {
            for (let i = 0; i < centers.length - 1; i += 1) {
              if (f <= centers[i + 1]) {
                m = lerp(minutes[i], minutes[i + 1], smooth((f - centers[i]) / (centers[i + 1] - centers[i])));
                break;
              }
            }
          }
          // Until the scrub starts, the entrance owns the clock text (it counts up while the section scrolls in).
          if (!(introActive && p === 0)) {
            clockEl.textContent = formatTime(m);
          }

          stations.forEach((el, i) => {
            const w = widths[i];
            const t = (f - centers[i]) / w;
            // Full strength while the chip is near it. Ahead of the chip a station rises from dim; behind it, it
            // settles a little lower.
            const opacity =
              t < 0
                ? lerp(1, DIM_AHEAD, clamp((-t - 0.35) / 0.9))
                : lerp(1, DIM_BEHIND, clamp((t - 0.5) / 1));
            el.style.opacity = String(Math.round(opacity * 1000) / 1000);
            // The motion starts when the chip is ANIM_LEAD of a card away and is finished just after it arrives, so the
            // station is complete while the eye is on it.
            // The first station plays through the hold, by the scroll; the others by how near the chip is.
            subs[i].progress(i === 0 ? clamp(p / HOLD) : clamp((f - (centers[i] - w * ANIM_LEAD)) / (w * ANIM_SPAN)));
            const isReached = f >= centers[i] - w * 0.05;
            if (isReached !== reached[i]) {
              reached[i] = isReached;
              el.classList.toggle("is-reached", isReached);
            }
          });
        };

        try {
          root.classList.add(PINNED_CLASS);
          measure();
          stations.forEach((el) => {
            const key = el.dataset.station ?? "";
            const build = BUILDERS[key];
            subs.push(build ? build(el) : done(make()));
          });
          gsap.set(token, { yPercent: -50 });
          gsap.set(railFill, { scaleX: 0, transformOrigin: "0 50%" });
          gsap.set(progressEl, { scaleX: 0, transformOrigin: "0 50%" });
          render(0);

          try {
            const count = { m: 360 };
            const firstCard = [...(introCard ? [introCard] : []), ...(introCaption ? [introCaption] : [])];
            // Every tween states its start explicitly, so nothing depends on what was hidden when it was built.
            const lazy = { immediateRender: false };
            intro = gsap
              .timeline({ paused: true, defaults: { ease: "power3.out" } })
              .fromTo(clockEl, { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.5, ...lazy }, 0)
              .fromTo(
                count,
                { m: 360 },
                {
                  m: minutes[0],
                  duration: 1.1,
                  ease: "power2.out",
                  ...lazy,
                  onUpdate: () => {
                    if (state.p === 0) {
                      clockEl.textContent = formatTime(count.m);
                    }
                  },
                },
                0,
              )
              .fromTo(introHead, { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.5, ...lazy }, 0.12)
              .fromTo(rail, { clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0% 0 0)", duration: 0.7, ease: "power2.inOut", ...lazy }, 0.3)
              .fromTo(token, { opacity: 0, scale: 0.6 }, { opacity: 1, scale: 1.22, duration: 0.14, ease: "power2.out", ...lazy }, 0.85)
              .to(token, { scale: 1, duration: 0.22, ease: "power2.inOut" }, 0.99)
              .fromTo(firstCard, { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.5, ...lazy }, 1.05);
            // The trigger exists before anything is hidden. The entrance is scrubbed by the scroll, from the track's top edge
            // entering the screen until it pins, so a fast scroller sees it at their own speed and scrolling back undoes it.
            introTrigger = ScrollTrigger.create({ trigger: track, start: INTRO_START, end: "top top", scrub: 0.5, animation: intro });
            gsap.set(clockEl, { opacity: 0, y: 16 });
            clockEl.textContent = formatTime(360);
            gsap.set(introHead, { opacity: 0, y: 16 });
            gsap.set(rail, { clipPath: "inset(0 100% 0 0)" });
            gsap.set(token, { opacity: 0, scale: 0.6 });
            gsap.set(firstCard, { opacity: 0, y: 16 });
            introActive = true;
          } catch {
            introTrigger?.kill(true);
            intro?.kill();
            intro = undefined;
            introActive = false;
            clearIntroInline();
            clockEl.textContent = formatTime(minutes[0]);
            gsap.set(token, { opacity: 1, scale: 1 });
          }

          tween = gsap.to(state, {
            p: 1,
            ease: "none",
            onUpdate: () => render(state.p),
            scrollTrigger: { trigger: track, start: "top top", end: "bottom bottom", scrub: SCRUB_LAG, invalidateOnRefresh: true },
          });
          const onRefresh = () => {
            measure();
            render(state.p);
          };
          ScrollTrigger.addEventListener("refresh", onRefresh);
          removeRefresh = () => ScrollTrigger.removeEventListener("refresh", onRefresh);
          ScrollTrigger.refresh();
        } catch {
          // If anything fails, drop the pinned layout and every inline state: the stacked, finished stations show.
          removeRefresh?.();
          introTrigger?.kill(true);
          intro?.kill();
          introActive = false;
          clockEl.textContent = formatTime(minutes[0]);
          tween?.scrollTrigger?.kill(true);
          tween?.kill();
          subs.forEach((s) => s.kill());
          root.classList.remove(PINNED_CLASS);
          for (const el of within(root, "[data-final]")) {
            el.textContent = el.dataset.final ?? el.textContent;
          }
          for (const el of within(root, "*")) {
            el.style.removeProperty("transform");
            el.style.removeProperty("opacity");
            el.style.removeProperty("clip-path");
            el.style.removeProperty("background-color");
            el.style.removeProperty("transform-origin");
            el.style.removeProperty("scale");
            el.style.removeProperty("rotate");
          }
          return;
        }

        return () => {
          removeRefresh?.();
          introTrigger?.kill(true);
          intro?.kill();
          introActive = false;
          clearIntroInline();
          clockEl.textContent = STATIONS[0].time;
          tween?.scrollTrigger?.kill(true);
          tween?.kill();
          subs.forEach((s) => s.kill());
          root.classList.remove(PINNED_CLASS);
          track.style.removeProperty("--journey-length");
          rail.style.removeProperty("left");
          rail.style.removeProperty("width");
          stations.forEach((el) => el.classList.remove("is-reached"));
          for (const el of within(root, "[data-final]")) {
            el.textContent = el.dataset.final ?? el.textContent;
          }
          for (const el of [...everything, ...within(root, "[data-anim]"), ...within(root, '[data-focus="row"] > td')]) {
            el.style.removeProperty("transform");
            el.style.removeProperty("opacity");
            el.style.removeProperty("clip-path");
            el.style.removeProperty("background-color");
            el.style.removeProperty("transform-origin");
            el.style.removeProperty("scale");
            el.style.removeProperty("rotate");
          }
        };
      });
    },
    { scope: sectionRef },
  );

  return (
    <section id="showcase" data-tone="dark" className="w-journey" ref={sectionRef}>
      <div className="w-journey-track">
        <div className="w-journey-stage">
          <div className="w-journey-head">
            <p className="w-journey-clock" data-anim="journey-clock" aria-hidden="true">
              {STATIONS[0].time}
            </p>
            <div className="w-journey-intro">
              <h2 className="w-journey-title">{copy.journey.title}</h2>
              <p className="w-journey-lead">{copy.journey.lead}</p>
            </div>
            <div className="w-journey-skips">
              <a className="w-journey-skip" href="#more">
                {copy.journey.skipList}
                <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
                  <path d="M4 6.5l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </a>
              <a className="w-journey-skip" href="#demo">
                {copy.journey.skip}
                <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
                  <path d="M4 6.5l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </a>
            </div>
          </div>

          <div className="w-journey-strip">
            <div className="w-journey-rail" aria-hidden="true">
              <span className="w-journey-rail-fill" />
            </div>
            <span className="w-journey-token" aria-hidden="true">
              {copy.journey.person}
            </span>
            <span className="w-journey-slip" aria-hidden="true" />
            <ol className="w-journey-stations">
              {STATIONS.map((station) => (
                <li key={station.key} className="w-journey-station" data-station={station.key}>
                  <span className="w-journey-time">{station.time}</span>
                  <span className="w-journey-node" aria-hidden="true" />
                  <div className="w-journey-card">{MOCKS[station.key]}</div>
                  <div className="w-journey-caption">
                    <h3 className="w-journey-station-title">{station.title}</h3>
                    <p className="w-journey-station-text">{station.text}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>

          <div className="w-journey-progress" aria-hidden="true">
            <span className="w-journey-progress-fill" data-anim="journey-progress" />
          </div>
        </div>
      </div>
    </section>
  );
}
