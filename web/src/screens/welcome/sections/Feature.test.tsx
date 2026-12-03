import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { copy } from "../copy";
import { ImportVisual, LawVisual, SelfFormVisual, TemplateVisual } from "../mock/FeatureVisuals";
import { Feature } from "./Feature";

afterEach(cleanup);

describe("Feature", () => {
  it("renders the title, the lead, every point and the picture", () => {
    const f = copy.features.template;
    const { container } = render(
      <Feature id="template" tone="light" {...f}>
        <p>picture</p>
      </Feature>,
    );
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe(f.title);
    expect(screen.getByText(f.lead)).toBeTruthy();
    expect(container.querySelectorAll(".w-feature-points li")).toHaveLength(f.points.length);
    expect(screen.getByText("picture")).toBeTruthy();
    expect(container.querySelector("section")?.getAttribute("data-tone")).toBe("light");
  });

  it("puts the picture first on wide screens only when flipped", () => {
    const f = copy.features.law;
    const { container, rerender } = render(
      <Feature id="x" tone="dark" {...f}>
        <p>p</p>
      </Feature>,
    );
    expect(container.querySelector(".w-feature-inner--flip")).toBeNull();
    rerender(
      <Feature id="x" tone="dark" flip {...f}>
        <p>p</p>
      </Feature>,
    );
    expect(container.querySelector(".w-feature-inner--flip")).not.toBeNull();
  });
});

describe("TemplateVisual", () => {
  it("shows the first order type and refills the sheet when another type is picked", () => {
    const types = copy.features.template.visual.types;
    render(<TemplateVisual />);
    const sheet = screen.getByTestId("fv-sheet");
    expect(sheet.textContent).toContain(types[0].label);

    fireEvent.click(screen.getByRole("button", { name: types[1].name }));
    expect(sheet.textContent).toContain(types[1].label);
    expect(sheet.textContent).toContain(types[1].value);
    expect(sheet.textContent).not.toContain(types[0].label);
    expect(screen.getByRole("button", { name: types[1].name }).getAttribute("aria-pressed")).toBe("true");
  });

  it("uses only real order type names", () => {
    const names = copy.features.template.visual.types.map((t) => t.name);
    for (const name of names) {
      expect(["Ажилд орсон", "Албан тушаал сольсон", "Хэлтэс, салбар шилжсэн", "Ажлаас гарсан", "Тэтгэвэрт гарсан", "Төрөл солигдсон"]).toContain(name);
    }
  });
});

describe("the static pictures", () => {
  it("name themselves for assistive technology", () => {
    render(
      <>
        <ImportVisual />
        <SelfFormVisual />
        <LawVisual />
      </>,
    );
    expect(screen.getByRole("img", { name: copy.features.import.visual.frame })).toBeTruthy();
    expect(screen.getByRole("img", { name: copy.features.selfForm.visual.frame })).toBeTruthy();
    expect(screen.getByRole("img", { name: copy.features.law.visual.frame })).toBeTruthy();
  });
});
