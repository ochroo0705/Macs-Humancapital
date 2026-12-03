import { useEffect } from "react";
import "./welcome.css";
import { DemoSection } from "./sections/DemoSection";
import { BackToTop } from "./BackToTop";
import { Faq } from "./sections/Faq";
import { Feature } from "./sections/Feature";
import { Hero } from "./sections/Hero";
import { ImportVisual, LawVisual, SelfFormVisual, TemplateVisual } from "./mock/FeatureVisuals";
import { Macs } from "./sections/Macs";
import { Showcase } from "./sections/Showcase";
import { Story } from "./sections/Story";
import { Footer } from "./Footer";
import { copy } from "./copy";
import { canAnimate } from "./motion";
import { TopBar } from "./TopBar";
import { PageScrollbar } from "../../widgets/Scrollbar";

// The welcome page. welcome.css is imported here only, so the palette and layout ship inside the lazy chunk.
// Tone runs dark (hero), light (template), dark (import), light (macs), dark (self-form), light (law), dark (story), dark (showcase), light (faq), dark (demo). Each section paints its own background, so the
// change of tone needs no extra CSS. The top bar is not sticky, so the #demo and #showcase links need no offset.
export default function WelcomePage() {
  // The page sets its own title and puts the previous one back on leaving, so the app's title is not changed.
  useEffect(() => {
    const previous = document.title;
    document.title = copy.brand;
    return () => {
      document.title = previous;
    };
  }, []);

  // Smooth in-page scrolling only when motion is allowed. It is set on the root element and restored on leaving,
  // so it does not leak into the app.
  useEffect(() => {
    if (!canAnimate()) {
      return;
    }
    const root = document.documentElement;
    const previous = root.style.scrollBehavior;
    root.style.scrollBehavior = "smooth";
    return () => {
      root.style.scrollBehavior = previous;
    };
  }, []);

  return (
    <div className="welcome">
      <TopBar />
      <main data-testid="welcome-page">
        <Hero />
        <Feature id="template" tone="light" {...copy.features.template}>
          <TemplateVisual />
        </Feature>
        <Feature id="import" tone="dark" flip {...copy.features.import}>
          <ImportVisual />
        </Feature>
        <Macs />
        <Feature id="self-form" tone="dark" {...copy.features.selfForm}>
          <SelfFormVisual />
        </Feature>
        <Feature id="law" tone="light" flip {...copy.features.law}>
          <LawVisual />
        </Feature>
        <Story />
        <Showcase />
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
