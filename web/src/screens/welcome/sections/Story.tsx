import { useGSAP } from "@gsap/react";
import { useRef } from "react";
import { copy } from "../copy";
import { EASE, ScrollTrigger, canAnimate, gsap, registerGsap } from "../motion";
import "./story.css";

const STEPS = copy.story.steps;
// 14 days in the calendar card; the leave covers days 4 to 6 (0-based).
const DAYS = Array.from({ length: 14 }, (_, i) => i);
const LEAVE_DAYS = new Set([4, 5, 6]);
const DIM = 0.3;

// "One day in one place": a single leave request goes from request to approval to recorded leave to calendar in four beats.
// Static by default: every card shows its finished state and the clock reads the last time. When motion can run, the
// story plays once as the section scrolls into view, and a button replays it. Nothing is hidden by CSS.
export function Story() {
  const sectionRef = useRef<HTMLElement>(null);
  const replayRef = useRef<HTMLButtonElement>(null);
  const replay = useRef<(() => void) | null>(null);

  useGSAP(
    () => {
      const root = sectionRef.current;
      if (!root || !canAnimate()) {
        return;
      }
      const pick = (selector: string) => Array.from(root.querySelectorAll<HTMLElement>(selector));
      const one = (selector: string) => root.querySelector<HTMLElement>(selector);
      const steps = pick('[data-anim="story-step"]');
      const clock = one('[data-anim="story-clock"]');
      const token = pick('[data-anim="story-token"]');
      const fill = pick('[data-anim="story-fill"]');
      const chipPending = pick('[data-anim="story-chip-pending"]');
      const chipApproved = pick('[data-anim="story-chip-approved"]');
      const btn = pick('[data-anim="story-btn"]');
      const btnLabel = pick('[data-anim="story-btn-label"]');
      const btnDone = pick('[data-anim="story-btn-done"]');
      const seal = pick('[data-anim="story-seal"]');
      const sheetLines = pick('[data-anim="story-line"]');
      const cells = pick('[data-anim="story-cell"]');
      const everything = [
        ...steps, ...token, ...fill, ...chipPending, ...chipApproved, ...btn, ...btnLabel, ...btnDone, ...seal,
        ...sheetLines, ...cells,
      ];
      if (!clock || steps.length !== STEPS.length) {
        return;
      }

      try {
        registerGsap();
        // The beat where each step becomes the active one, in seconds. Token positions are the column centres.
        const AT = [0, 1.8, 4.2, 6.6];

        const setStart = () => {
          clock.textContent = STEPS[0].time;
          gsap.set(steps, { opacity: DIM });
          gsap.set(steps[0], { opacity: 1 });
          gsap.set(token, { left: "12.5%" });
          gsap.set(fill, { scaleX: 0, transformOrigin: "0 50%" });
          gsap.set(chipPending, { opacity: 1 });
          gsap.set(chipApproved, { opacity: 0 });
          gsap.set(btnLabel, { opacity: 1 });
          gsap.set(btnDone, { opacity: 0 });
          gsap.set(btn, { scale: 1 });
          gsap.set(seal, { opacity: 0, scale: 1.9, rotate: -14 });
          gsap.set(sheetLines, { scaleX: 0, transformOrigin: "0 50%" });
          gsap.set(cells, { scaleX: 0, transformOrigin: "0 50%" });
        };
        setStart();

        const tl = gsap.timeline({ paused: true, defaults: { ease: EASE }, onStart: setStart });
        for (let i = 1; i < STEPS.length; i += 1) {
          tl.call(() => {
            clock.textContent = STEPS[i].time;
          }, [], AT[i])
            .to(steps[i], { opacity: 1, duration: 0.5 }, AT[i])
            .to(steps[i - 1], { opacity: 0.55, duration: 0.5 }, AT[i])
            .to(fill, { scaleX: i / (STEPS.length - 1), duration: 0.8 }, AT[i] - 0.2)
            // The person chip hops to the new column with the same timing as the line, so the chip, the line, the
            // clock and the lit card all change together and read as one motion.
            .to(token, { left: `${12.5 + (75 * i) / (STEPS.length - 1)}%`, duration: 0.8 }, AT[i] - 0.2)
            .fromTo(clock, { y: 10 }, { y: 0, duration: 0.4, immediateRender: false }, AT[i]);
        }
        // Beat 2: the button is pressed, then the request chip turns green.
        tl.to(btn, { scale: 0.92, duration: 0.12 }, AT[1] + 0.5)
          .to(btn, { scale: 1, duration: 0.3, ease: "back.out(3)" }, AT[1] + 0.62)
          .to(btnLabel, { opacity: 0, duration: 0.2 }, AT[1] + 0.6)
          .to(btnDone, { opacity: 1, duration: 0.2 }, AT[1] + 0.62)
          .to(chipPending, { opacity: 0, duration: 0.25 }, AT[1] + 1)
          .to(chipApproved, { opacity: 1, duration: 0.25 }, AT[1] + 1.05);
        // Beat 3: the leave record writes itself and the check mark is stamped.
        tl.to(sheetLines, { scaleX: 1, duration: 0.45, stagger: 0.12 }, AT[2] + 0.2)
          .to(seal, { opacity: 1, scale: 1, rotate: 0, duration: 0.5, ease: "back.out(2.4)" }, AT[2] + 0.9);
        // Beat 4: the three leave days fill in on the calendar.
        tl.to(cells, { scaleX: 1, duration: 0.4, stagger: 0.15 }, AT[3] + 0.3);
        // The end: the whole day lit up, as the static markup shows it.
        tl.to(steps, { opacity: 1, duration: 0.6 }, AT[3] + 1.2);

        // Start when the cards (the stage) come into view, not the section: the heading and clock sit about 400px
        // above the cards, so a section trigger could start the story below the fold on a laptop screen.
        const trigger = ScrollTrigger.create({
          trigger: one(".w-story-stage") ?? root,
          start: "top 70%",
          once: true,
          onEnter: () => {
            tl.restart();
          },
        });
        replay.current = () => {
          trigger.kill();
          tl.restart();
        };
        if (replayRef.current) {
          replayRef.current.hidden = false;
        }
      } catch {
        // If anything fails, drop the hidden states and show the finished story.
        try {
          gsap.killTweensOf(everything);
        } catch {
          // Ignored: the inline reset below is what matters.
        }
        for (const el of everything) {
          el.style.removeProperty("transform");
          el.style.removeProperty("opacity");
          el.style.removeProperty("transform-origin");
          el.style.removeProperty("left");
        }
        clock.textContent = STEPS[STEPS.length - 1].time;
      }
    },
    { scope: sectionRef },
  );

  const last = STEPS[STEPS.length - 1];

  return (
    <section id="story" data-tone="dark" className="w-story" ref={sectionRef}>
      <div className="w-container">
        <div className="w-story-head">
          <div className="w-story-intro">
            <h2 className="w-story-title">{copy.story.title}</h2>
            <p className="w-story-lead">{copy.story.lead}</p>
            <button
              type="button"
              className="w-story-replay"
              ref={replayRef}
              hidden
              onClick={() => replay.current?.()}
            >
              {copy.story.replay}
            </button>
          </div>
          <p className="w-story-clock" data-anim="story-clock" aria-hidden="true">
            {last.time}
          </p>
        </div>

        <div className="w-story-stage">
          <div className="w-story-rail" aria-hidden="true">
            <span className="w-story-rail-line" />
            <span className="w-story-rail-fill" data-anim="story-fill" />
            <span className="w-story-token" data-anim="story-token">
              {copy.story.person}
            </span>
          </div>
          <ol className="w-story-track">
            {STEPS.map((step, index) => (
              <li key={step.time} className="w-story-step" data-anim="story-step">
                <span className="w-story-time">{step.time}</span>
                <div className="w-story-card">
                  {index === 0 ? (
                    <>
                      <p className="w-story-card-title">{copy.story.cardRequest.title}</p>
                      <p className="w-story-card-sub">
                        {copy.story.person} · {copy.story.cardRequest.days}
                      </p>
                      <span className="w-story-chip-cell">
                        <span className="w-story-chip w-story-chip--approved" data-anim="story-chip-approved">
                          {copy.story.cardRequest.approved}
                        </span>
                        <span className="w-story-chip w-story-chip--pending" data-anim="story-chip-pending" aria-hidden="true">
                          {copy.story.cardRequest.pending}
                        </span>
                      </span>
                    </>
                  ) : null}
                  {index === 1 ? (
                    <>
                      <p className="w-story-card-title">{copy.story.cardApprove.title}</p>
                      <p className="w-story-card-sub">{copy.story.person}</p>
                      <span className="w-story-btn" data-anim="story-btn">
                        <span className="w-story-btn-done" data-anim="story-btn-done">
                          ✓ {copy.story.cardApprove.done}
                        </span>
                        <span className="w-story-btn-label" data-anim="story-btn-label" aria-hidden="true">
                          {copy.story.cardApprove.button}
                        </span>
                      </span>
                    </>
                  ) : null}
                  {index === 2 ? (
                    <div className="w-story-sheet">
                      <p className="w-story-card-title">{copy.story.cardRecord.title}</p>
                      <span className="w-story-sheet-line" data-anim="story-line" />
                      <span className="w-story-sheet-line w-story-sheet-line--short" data-anim="story-line" />
                      <span className="w-story-sheet-line" data-anim="story-line" />
                      <span className="w-story-seal" data-anim="story-seal">
                        ✓
                      </span>
                    </div>
                  ) : null}
                  {index === 3 ? (
                    <>
                      <p className="w-story-card-title">{copy.story.cardCalendar.title}</p>
                      <div className="w-story-days" aria-hidden="true">
                        {DAYS.map((day) => (
                          <span key={day} className="w-story-day">
                            {LEAVE_DAYS.has(day) ? <span className="w-story-day-fill" data-anim="story-cell" /> : null}
                          </span>
                        ))}
                      </div>
                    </>
                  ) : null}
                </div>
                <h3 className="w-story-step-title">{step.title}</h3>
                <p className="w-story-step-text">{step.text}</p>
              </li>
            ))}
          </ol>
        </div>
      </div>
    </section>
  );
}
