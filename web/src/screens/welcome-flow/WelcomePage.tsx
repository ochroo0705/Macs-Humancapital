import Lenis from "lenis";
import "lenis/dist/lenis.css";
import { useEffect, useRef } from "react";
import "./welcome.css";
import { DemoSection } from "./sections/DemoSection";
import { BackToTop } from "./BackToTop";
import { Faq } from "./sections/Faq";
import { Fit } from "./sections/Fit";
import { Hero } from "./sections/Hero";
import { Macs } from "./sections/Macs";
import { More } from "./sections/More";
import { Journey } from "./sections/Journey";
import { RealScreen } from "./sections/RealScreen";
import { Footer } from "./Footer";
import { copy } from "./copy";
import { ScrollTrigger, canAnimate, gsap, registerGsap } from "./motion";
import { STOPS, dayLight } from "./dayLight";
import { TopBar } from "./TopBar";
import { PageScrollbar } from "../../widgets/Scrollbar";

// Experiment (continuous scroll): one fixed background behind the whole page, driven by a clock (dayLight) that follows how far
// the whole page is scrolled: dawn at the top, dusk at the bottom.
// Four palette layers cross-fade (dawn, midday, afternoon, dusk) and a beam of light, like sun through a window, changes
// its angle, place, warmth and strength with the time. A faint grain sits on top of the layers, under the content. Every
// section paints transparent (welcome.css). With reduced motion the clock never moves, so the page stays at dawn.
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const ramp = (m: number, from: number, to: number) => Math.min(1, Math.max(0, (m - from) / (to - from)));
const ease = (t: number) => t * t * (3 - 2 * t);

// The beam at each stop: where its top edge is (in vw), its tilt, its strength and its colour (r g b).
const BEAM = [
  { x: -12, rot: -48, op: 0.85, rgb: [255, 236, 205] },
  { x: 30, rot: -15, op: 1, rgb: [255, 246, 228] },
  { x: 68, rot: 20, op: 1, rgb: [255, 206, 142] },
  { x: 108, rot: 46, op: 0.3, rgb: [255, 168, 128] },
] as const;

function beamAt(m: number) {
  let i = 0;
  while (i < STOPS.length - 2 && m > STOPS[i + 1]) {
    i += 1;
  }
  const t = ease(ramp(m, STOPS[i], STOPS[i + 1]));
  const a = BEAM[i];
  const b = BEAM[i + 1];
  return {
    x: lerp(a.x, b.x, t),
    rot: lerp(a.rot, b.rot, t),
    op: lerp(a.op, b.op, t),
    rgb: a.rgb.map((c, k) => Math.round(lerp(c, b.rgb[k], t))).join(" "),
  };
}

function FlowBackground() {
  const layer = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = layer.current;
    if (!el) {
      return;
    }
    const l1 = el.querySelector<HTMLElement>(".w-flow-layer--1");
    const l2 = el.querySelector<HTMLElement>(".w-flow-layer--2");
    const l3 = el.querySelector<HTMLElement>(".w-flow-layer--3");
    const beam = el.querySelector<HTMLElement>(".w-flow-beam");
    if (!l1 || !l2 || !l3 || !beam) {
      return;
    }
    return dayLight.subscribe((m) => {
      // Each layer fades in over its own part of the day, on top of the one below: a chain of blends.
      l1.style.opacity = String(ease(ramp(m, STOPS[0], STOPS[1])));
      l2.style.opacity = String(ease(ramp(m, STOPS[1], STOPS[2])));
      l3.style.opacity = String(ease(ramp(m, STOPS[2], STOPS[3])));
      const b = beamAt(m);
      beam.style.transform = `translate3d(${b.x.toFixed(2)}vw, 0, 0) rotate(${b.rot.toFixed(2)}deg)`;
      beam.style.opacity = b.op.toFixed(3);
      beam.style.setProperty("--beam", b.rgb);
    });
  }, []);

  return (
    <div className="w-flow-bg" ref={layer} aria-hidden="true">
      <div className="w-flow-layer w-flow-layer--0" />
      <div className="w-flow-layer w-flow-layer--1" />
      <div className="w-flow-layer w-flow-layer--2" />
      <div className="w-flow-layer w-flow-layer--3" />
      <div className="w-flow-beam" />
      <div className="w-flow-grain" />
    </div>
  );
}

export default function WelcomePage() {
  // The page sets its own title and puts the previous one back on leaving, so the app's title is not changed.
  useEffect(() => {
    const previous = document.title;
    document.title = copy.brand;
    return () => {
      document.title = previous;
    };
  }, []);

  // The background clock follows the whole page's scroll: dawn at the top to dusk at the bottom, so every section sits in
  // its own part of the day, on phones and short screens too. The journey's clock label is its own story time and no longer
  // drives this. Reduced motion leaves the page at dawn.
  useEffect(() => {
    if (!canAnimate()) {
      return;
    }
    let trigger: ScrollTrigger | undefined;
    try {
      registerGsap();
      const apply = (progress: number) => dayLight.set(lerp(STOPS[0], STOPS[STOPS.length - 1], progress));
      trigger = ScrollTrigger.create({
        start: 0,
        end: "max",
        onUpdate: (self) => apply(self.progress),
        onRefresh: (self) => apply(self.progress),
      });
    } catch (error) {
      console.warn("Background clock is off:", error);
    }
    return () => {
      trigger?.kill();
      dayLight.set(STOPS[0]);
    };
  }, []);

  // Smooth scrolling for the wheel (Lenis), only when motion is allowed. It runs on GSAP's ticker and tells ScrollTrigger
  // about every scroll, so the journey's scrub and the wheel share one clock. Anchor links (the skip links, the nav) glide through Lenis too, in under a second so a skip feels like a skip. Touch
  // keeps the browser's own scrolling. It is created on arriving and destroyed on leaving, so it does not leak into the app.
  useEffect(() => {
    if (!canAnimate()) {
      return;
    }
    let lenis: Lenis | undefined;
    let tick: ((time: number) => void) | undefined;
    try {
      registerGsap();
      const instance = new Lenis({ anchors: { duration: 0.8, offset: -57 } });
      lenis = instance;
      instance.on("scroll", ScrollTrigger.update);
      tick = (time: number) => instance.raf(time * 1000);
      gsap.ticker.add(tick);
      gsap.ticker.lagSmoothing(0);
    } catch (error) {
      // Without it the page scrolls natively; nothing else depends on it.
      console.warn("Smooth scroll is off:", error);
    }
    return () => {
      if (tick) {
        gsap.ticker.remove(tick);
      }
      gsap.ticker.lagSmoothing(500, 33);
      lenis?.destroy();
    };
  }, []);

  return (
    <div className="welcome">
      <FlowBackground />
      <TopBar />
      <main data-testid="welcome-page">
        <Hero />
        <Macs />
        <Journey />
        <RealScreen />
        <More />
        <Fit />
        <Faq />
        <DemoSection />
      </main>
      <Footer />
      <BackToTop />
      {/* The app's page scrollbar (UI_RULES §4). It is mounted in AppShell, which the welcome page sits outside of. */}
      <PageScrollbar />
    </div>
  );
}
