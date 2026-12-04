// The field side panel: one button per field, grouped; the fields of other order types come last in their own group.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { FieldInfo } from "./editorDoc";
import { FieldPanel } from "./FieldPanel";

const GROUPS: { group: string; items: FieldInfo[] }[] = [
  {
    group: "Ажилтан",
    items: [
      { name: "full_name", label: "Овог нэр", meaning: "Ажилтны бүтэн нэр", for_this_type: true },
      { name: "position", label: "Албан тушаал", meaning: "Албан тушаал", for_this_type: true },
    ],
  },
];
const OTHER: FieldInfo[] = [{ name: "salary", label: "Цалин", meaning: "Сарын цалин", for_this_type: false }];

afterEach(() => {
  cleanup();
});

describe("FieldPanel", () => {
  it("each field is a button showing its label, with its meaning as the tooltip", () => {
    render(<FieldPanel groups={GROUPS} otherFields={[]} disabled={false} onPick={() => {}} />);
    const button = screen.getByRole("button", { name: "Овог нэр" });
    expect(button.getAttribute("title")).toBe("Ажилтны бүтэн нэр");
    expect(button.className).toContain("min-h-11");
  });

  it("clicking a field button calls onPick with its name", () => {
    const onPick = vi.fn();
    render(<FieldPanel groups={GROUPS} otherFields={[]} disabled={false} onPick={onPick} />);
    fireEvent.click(screen.getByRole("button", { name: "Албан тушаал" }));
    expect(onPick).toHaveBeenCalledWith("position");
  });

  it("disabled buttons ignore clicks", () => {
    const onPick = vi.fn();
    render(<FieldPanel groups={GROUPS} otherFields={OTHER} disabled onPick={onPick} />);
    const button = screen.getByRole("button", { name: "Овог нэр" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    expect(onPick).not.toHaveBeenCalled();
  });

  it("the other-type group comes last and is closed", () => {
    const { container } = render(<FieldPanel groups={GROUPS} otherFields={OTHER} disabled={false} onPick={() => {}} />);
    const groups = Array.from(container.querySelectorAll("details"));
    expect(groups).toHaveLength(2);
    expect(groups[0].querySelector("summary")?.textContent).toBe("Ажилтан");
    expect(groups[0].hasAttribute("open")).toBe(true);
    expect(groups[1].querySelector("summary")?.textContent).toBe("Бусад төрлийн талбар");
    expect(groups[1].hasAttribute("open")).toBe(false);
    expect(screen.getByRole("button", { name: "Цалин" })).toBeTruthy();
  });

  it("omits the other-type group when there are no other fields", () => {
    const { container } = render(<FieldPanel groups={GROUPS} otherFields={[]} disabled={false} onPick={() => {}} />);
    expect(container.querySelectorAll("details")).toHaveLength(1);
    expect(screen.queryByText("Бусад төрлийн талбар")).toBeNull();
  });

  it("shows the empty note when no field fits this type", () => {
    render(<FieldPanel groups={[]} otherFields={OTHER} disabled={false} onPick={() => {}} />);
    expect(screen.getByText("Энэ төрөлд тохирох талбар алга.")).toBeTruthy();
  });

  it("does not show the empty note when a group has fields", () => {
    render(<FieldPanel groups={GROUPS} otherFields={[]} disabled={false} onPick={() => {}} />);
    expect(screen.queryByText("Энэ төрөлд тохирох талбар алга.")).toBeNull();
  });
});
