import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ImportSteps } from "./ImportSteps";

describe("ImportSteps", () => {
  afterEach(() => cleanup());

  it("marks only the given step current", () => {
    render(<ImportSteps step={3} />);

    expect(screen.getByRole("list", { name: "Импортын алхамууд" })).toBeTruthy();
    const items = screen.getAllByRole("listitem");
    expect(items.map((item) => item.textContent)).toEqual([
      "1. Файл оруулах",
      "2. Багана холбох",
      "3. Урьдчилан харах",
      "4. Импорт",
    ]);
    expect(items.map((item) => item.getAttribute("aria-current"))).toEqual([null, null, "step", null]);
    expect(items[2].className).toContain("bg-violet-600");
    expect(items[0].className).toContain("bg-slate-200");
  });
});
