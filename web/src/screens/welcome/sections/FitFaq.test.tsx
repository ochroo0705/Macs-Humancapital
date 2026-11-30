import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { copy } from "../copy";
import { Faq } from "./Faq";
import { Fit } from "./Fit";
import { Macs } from "./Macs";

afterEach(cleanup);

describe("Fit", () => {
  it("renders the title, and every size item", () => {
    const { container } = render(<Fit />);

    expect(container.querySelector("section")?.id).toBe("fit");
    expect(screen.getByRole("heading", { level: 2, name: copy.fit.title })).toBeTruthy();
    for (const item of copy.fit.sizes) {
      expect(screen.getByRole("heading", { level: 3, name: item.title })).toBeTruthy();
    }
  });
});

describe("Faq", () => {
  it("renders one details item per question, closed by default", () => {
    const { container } = render(<Faq />);

    expect(container.querySelector("section")?.id).toBe("faq");
    const items = container.querySelectorAll("details");
    expect(items).toHaveLength(copy.faq.items.length);
    items.forEach((item, index) => {
      expect(item.open).toBe(false);
      expect(item.querySelector("summary")?.textContent).toBe(copy.faq.items[index].q);
      expect(item.textContent).toContain(copy.faq.items[index].a);
    });
  });
});

describe("Macs", () => {
  it("states how the module joins MACS and that MACS XE4 keeps running, with the facts list", () => {
    const { container } = render(<Macs />);

    expect(container.querySelector("section")?.id).toBe("macs");
    expect(screen.getByRole("heading", { level: 2, name: copy.macs.title })).toBeTruthy();
    expect(screen.getByText(copy.macs.lead)).toBeTruthy();
    expect(screen.getByRole("heading", { level: 3, name: copy.macs.xe4Title })).toBeTruthy();
    expect(screen.getByText(copy.macs.xe4Text)).toBeTruthy();
    expect(container.querySelectorAll("dt")).toHaveLength(copy.macs.facts.length);
    for (const fact of copy.macs.facts) {
      expect(screen.getByText(fact.term)).toBeTruthy();
      expect(screen.getByText(fact.text)).toBeTruthy();
    }
  });
});
