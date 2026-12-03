import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { components } from "../../../api/schema";
import { ScopeBlock } from "./ScopeBlock";

type ScopeData = components["schemas"]["ScopeIO"];
type NamedOption = components["schemas"]["NamedOptionOut"];

const BRANCHES: NamedOption[] = [
  { id: 1, name: "Улаанбаатар" },
  { id: 2, name: "Дархан" },
  { id: 3, name: "Эрдэнэт" },
];
const DEPARTMENTS: NamedOption[] = [
  { id: 10, name: "Санхүү" },
  { id: 11, name: "Хүний нөөц" },
];

const OFF: ScopeData = {
  limited: false,
  branch_ids: [],
  department_ids: [],
  include_sub_departments: false,
  own_team: false,
};

function renderBlock(props: Partial<Parameters<typeof ScopeBlock>[0]> = {}) {
  const onChange = vi.fn();
  const utils = render(
    <ScopeBlock value={OFF} branches={BRANCHES} departments={DEPARTMENTS} onChange={onChange} {...props} />,
  );
  return { ...utils, onChange };
}

const LIMIT_LABEL = "Хязгаарлах";

describe("ScopeBlock", () => {
  afterEach(() => {
    cleanup();
  });

  it("hides the lists until «Хязгаарлах» is on", () => {
    const { rerender, onChange } = renderBlock();
    expect(screen.getByRole("switch", { name: LIMIT_LABEL })).toBeTruthy();
    expect(screen.queryByText("Улаанбаатар")).toBeNull();
    expect(screen.queryByText("Санхүү")).toBeNull();
    expect(screen.queryByText("Дэд хэлтсүүдийг оролцуулах")).toBeNull();
    fireEvent.click(screen.getByRole("switch", { name: LIMIT_LABEL }));
    expect(onChange).toHaveBeenCalledWith({ ...OFF, limited: true });
    rerender(
      <ScopeBlock value={{ ...OFF, limited: true }} branches={BRANCHES} departments={DEPARTMENTS} onChange={onChange} />,
    );
    expect(screen.getByText("Улаанбаатар")).toBeTruthy();
    expect(screen.getByText("Санхүү")).toBeTruthy();
    expect(screen.getByText("Дэд хэлтсүүдийг оролцуулах")).toBeTruthy();
    expect(screen.getByText("Миний удирдлаган дахь ажилтнууд")).toBeTruthy();
  });

  it("ticking a branch calls onChange with sorted branch_ids", () => {
    const { onChange } = renderBlock({ value: { ...OFF, limited: true, branch_ids: [3] } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Улаанбаатар" }));
    expect(onChange).toHaveBeenCalledWith({ ...OFF, limited: true, branch_ids: [1, 3] });
  });

  it("unticking a branch removes its id", () => {
    const { onChange } = renderBlock({ value: { ...OFF, limited: true, branch_ids: [1, 3] } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Эрдэнэт" }));
    expect(onChange).toHaveBeenCalledWith({ ...OFF, limited: true, branch_ids: [1] });
  });

  it("ticking a department calls onChange with sorted department_ids", () => {
    const { onChange } = renderBlock({ value: { ...OFF, limited: true, department_ids: [11] } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Санхүү" }));
    expect(onChange).toHaveBeenCalledWith({ ...OFF, limited: true, department_ids: [10, 11] });
  });

  it("the two checkboxes toggle their own fields", () => {
    const { onChange } = renderBlock({ value: { ...OFF, limited: true } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Дэд хэлтсүүдийг оролцуулах" }));
    expect(onChange).toHaveBeenLastCalledWith({ ...OFF, limited: true, include_sub_departments: true });
    fireEvent.click(screen.getByRole("checkbox", { name: "Миний удирдлаган дахь ажилтнууд" }));
    expect(onChange).toHaveBeenLastCalledWith({ ...OFF, limited: true, own_team: true });
  });

  it("shows the error lines under the block, announced as an alert", () => {
    renderBlock({ value: { ...OFF, limited: true }, error: ["Салбар буруу байна."] });
    const alert = screen.getByRole("alert");
    expect(alert.textContent).toContain("Салбар буруу байна.");
    expect(screen.getByText("Салбар буруу байна.").className).toContain("text-red");
  });

  it("shows the empty-list lines when there are no branches or departments", () => {
    renderBlock({ value: { ...OFF, limited: true }, branches: [], departments: [] });
    expect(screen.getByText("Салбар бүртгэгдээгүй.")).toBeTruthy();
    expect(screen.getByText("Хэлтэс бүртгэгдээгүй.")).toBeTruthy();
    expect(screen.queryByText("Жагсаалт хоосон байна.")).toBeNull();
  });

  it("shows the help texts of the two lists", () => {
    renderBlock({ value: { ...OFF, limited: true } });
    expect(screen.getByText("Сонгосон салбарын ажилтнууд.")).toBeTruthy();
    expect(screen.getByText("Сонгосон хэлтсийн ажилтнууд.")).toBeTruthy();
  });

  it("disabled blocks changes on every control (fieldset and row guards)", () => {
    const { onChange } = renderBlock({ value: { ...OFF, limited: true }, disabled: true });
    const limit = screen.getByRole("switch", { name: LIMIT_LABEL }) as HTMLInputElement;
    expect(limit.disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: "Улаанбаатар" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Дэд хэлтсүүдийг оролцуулах" }));
    fireEvent.click(limit);
    expect(onChange).not.toHaveBeenCalled();
  });

  it("turning «Хязгаарлах» off keeps the stored ids", () => {
    const { onChange } = renderBlock({
      value: { ...OFF, limited: true, branch_ids: [2], department_ids: [10], own_team: true },
    });
    fireEvent.click(screen.getByRole("switch", { name: LIMIT_LABEL }));
    expect(onChange).toHaveBeenCalledWith({
      limited: false,
      branch_ids: [2],
      department_ids: [10],
      include_sub_departments: false,
      own_team: true,
    });
  });
});
