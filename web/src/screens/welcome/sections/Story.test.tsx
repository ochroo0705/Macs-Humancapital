import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { copy } from "../copy";
import { gsap } from "../motion";
import { Story } from "./Story";

function stubMatchMedia(matches: boolean) {
  const stub = (query: string) => ({
    matches,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
  });
  vi.stubGlobal("matchMedia", vi.fn(stub));
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  delete (window as { matchMedia?: unknown }).matchMedia;
});

const last = copy.story.steps[copy.story.steps.length - 1];

describe("Story (reduced-motion path)", () => {
  it("renders the heading, all four steps and the finished clock", () => {
    stubMatchMedia(true);
    const { container } = render(<Story />);

    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe(copy.story.title);
    expect(container.querySelectorAll('[data-anim="story-step"]')).toHaveLength(copy.story.steps.length);
    for (const step of copy.story.steps) {
      expect(screen.getByText(step.title)).toBeTruthy();
    }
    expect(container.querySelector('[data-anim="story-clock"]')?.textContent).toBe(last.time);
  });

  it("leaves no inline opacity or transform and keeps the replay button hidden", () => {
    stubMatchMedia(true);
    const { container } = render(<Story />);

    for (const el of Array.from(container.querySelectorAll<HTMLElement>("*"))) {
      expect(el.style.opacity, el.className).toBe("");
      expect(el.style.transform, el.className).toBe("");
    }
    expect(container.querySelector<HTMLButtonElement>(".w-story-replay")?.hidden).toBe(true);
    expect(vi.spyOn(gsap, "timeline")).not.toHaveBeenCalled();
  });
});

describe("Story (animated path)", () => {
  it("starts on the first time, dims the later steps and shows the replay button", () => {
    stubMatchMedia(false);
    const { container } = render(<Story />);

    expect(container.querySelector('[data-anim="story-clock"]')?.textContent).toBe(copy.story.steps[0].time);
    const steps = Array.from(container.querySelectorAll<HTMLElement>('[data-anim="story-step"]'));
    expect(steps[0].style.opacity).toBe("1");
    expect(Number(steps[3].style.opacity)).toBeLessThan(1);
    expect(container.querySelector<HTMLButtonElement>(".w-story-replay")?.hidden).toBe(false);
  });

  it("ends on the finished state: last time, approved chip, seal stamped, every step lit", () => {
    stubMatchMedia(false);
    const { container } = render(<Story />);
    const story = gsap.globalTimeline.getChildren(false, false, true).find((t) => t.duration() > 6);
    expect(story).toBeTruthy();
    (story as gsap.core.Timeline).progress(1);

    expect(container.querySelector('[data-anim="story-clock"]')?.textContent).toBe(last.time);
    expect(container.querySelector<HTMLElement>('[data-anim="story-chip-approved"]')?.style.opacity).toBe("1");
    expect(container.querySelector<HTMLElement>('[data-anim="story-seal"]')?.style.opacity).toBe("1");
    const steps = Array.from(container.querySelectorAll<HTMLElement>('[data-anim="story-step"]'));
    expect(Number(steps[3].style.opacity)).toBe(1);
  });

  it("keeps the finished story visible when the timeline throws", () => {
    stubMatchMedia(false);
    vi.spyOn(gsap, "timeline").mockImplementation(() => {
      throw new Error("timeline failed");
    });
    const { container } = render(<Story />);

    expect(container.querySelector('[data-anim="story-clock"]')?.textContent).toBe(last.time);
    const hidden = Array.from(container.querySelectorAll<HTMLElement>("*")).filter(
      (el) => el.style.opacity !== "" || el.style.transform !== "",
    );
    expect(hidden.map((el) => el.className)).toEqual([]);
  });
});
