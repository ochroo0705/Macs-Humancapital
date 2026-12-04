import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { CompanyValues } from "../../../api/adminCompany";
import { LetterheadMock } from "./LetterheadMock";

// The paper picture of the letterhead: its lines come from the typed (unsaved) name boxes, the presets from the values.
const BASE: CompanyValues = {
  letterhead_lines: "{company_name}\n{director_name}",
  letterhead_logo_place: "left",
  letterhead_text_align: "left",
  letterhead_logo_size: "medium",
  letterhead_rule: false,
};

afterEach(() => cleanup());

describe("LetterheadMock", () => {
  it("is an image with the Mongolian name, and it draws the lines from the typed names", () => {
    render(<LetterheadMock values={BASE} companyName="Инфо ХХК" directorName="Б. Болд" />);
    const paper = screen.getByRole("img", { name: "Тушаалын дээд хэсгийн урьдчилсан харагдац" });
    expect(paper.textContent).toContain("Инфо ХХК");
    expect(paper.textContent).toContain("Б. Болд");
  });

  it("replaces the tokens with the names it is given, so a typed name shows at once", () => {
    const { rerender } = render(<LetterheadMock values={BASE} companyName="Анхны" directorName="" />);
    expect(screen.getByText("Анхны")).toBeTruthy();
    rerender(<LetterheadMock values={BASE} companyName="Шинэ нэр" directorName="" />);
    expect(screen.getByText("Шинэ нэр")).toBeTruthy();
    expect(screen.queryByText("Анхны")).toBeNull();
  });

  it("drops a line that is empty after the names are put in", () => {
    const { container } = render(<LetterheadMock values={BASE} companyName="Инфо" directorName="" />);
    expect(container.querySelectorAll(".lh-text p")).toHaveLength(1);
  });

  it("shows markup in a typed name as literal text, never as an element", () => {
    const { container } = render(<LetterheadMock values={BASE} companyName="<b>x</b>" directorName="" />);
    expect(screen.getByText("<b>x</b>")).toBeTruthy();
    expect(container.querySelector("b")).toBeNull();
  });

  it("shows markup in a typed line as literal text", () => {
    const { container } = render(
      <LetterheadMock values={{ ...BASE, letterhead_lines: "<b>x</b>" }} companyName="" directorName="" />,
    );
    expect(screen.getByText("<b>x</b>")).toBeTruthy();
    expect(container.querySelector("b")).toBeNull();
  });

  it("shows the empty-lines text when there are no lines", () => {
    render(<LetterheadMock values={{ ...BASE, letterhead_lines: "" }} companyName="" directorName="" />);
    expect(screen.getByText("Хаяг, утасны мөр хоосон байна")).toBeTruthy();
  });

  it("hides the text and keeps the logo box for the logo-only preset", () => {
    render(<LetterheadMock values={{ ...BASE, letterhead_logo_place: "logo_only" }} companyName="Инфо" directorName="" />);
    expect(screen.queryByText("Инфо")).toBeNull();
    expect(screen.getByText("Лого")).toBeTruthy();
  });

  it("adds the rule class only when the rule is on", () => {
    const { rerender } = render(<LetterheadMock values={BASE} companyName="" directorName="" />);
    expect(screen.getByRole("img").classList.contains("lh-rule")).toBe(false);
    rerender(<LetterheadMock values={{ ...BASE, letterhead_rule: true }} companyName="" directorName="" />);
    expect(screen.getByRole("img").classList.contains("lh-rule")).toBe(true);
  });

  it("falls back to the default preset for an unknown place, alignment or size", () => {
    render(
      <LetterheadMock
        values={{ ...BASE, letterhead_logo_place: "nowhere", letterhead_text_align: "justify", letterhead_logo_size: "huge" }}
        companyName=""
        directorName=""
      />,
    );
    const paper = screen.getByRole("img");
    expect(paper.classList.contains("lh-place-left")).toBe(true);
    expect(paper.classList.contains("lh-align-left")).toBe(true);
    expect(paper.classList.contains("lh-size-medium")).toBe(true);
  });
});
