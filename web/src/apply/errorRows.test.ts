import { describe, expect, it } from "vitest";
import { errorsOnScreen, screenIndexOf, type FormValues } from "./formState";
import { firstErrorStep } from "./steps";

const VALUES: FormValues = {
  person: { family_name: "Бат" },
  contact: {},
  // Row 0 is blank (dropped from the send), so the server's education.0 is the screen's row 1.
  education: [{ org_name: "" }, { org_name: "Их сургууль", start_year: "abc" }],
  family: [{ name: "" }, { name: "" }, { name: "Сараа" }],
};

describe("screenIndexOf", () => {
  it("returns the on-screen index of the k-th non-blank row", () => {
    expect(screenIndexOf(VALUES.education, 0)).toBe(1);
    expect(screenIndexOf(VALUES.family, 0)).toBe(2);
  });

  it("returns -1 when there is no such row", () => {
    expect(screenIndexOf(VALUES.education, 1)).toBe(-1);
    expect(screenIndexOf([], 0)).toBe(-1);
  });

  it("counts from the first row when none is blank", () => {
    const rows = [{ org_name: "A" }, { org_name: "B" }];
    expect(screenIndexOf(rows, 0)).toBe(0);
    expect(screenIndexOf(rows, 1)).toBe(1);
  });
});

describe("errorsOnScreen", () => {
  it("moves an education error from the server index to the on-screen row past a blank row", () => {
    const shown = errorsOnScreen({ "education.0.start_year": ["Жил буруу."] }, VALUES);
    expect(shown).toEqual({ "education.1.start_year": ["Жил буруу."] });
  });

  it("moves a family error the same way, past two blank rows", () => {
    const shown = errorsOnScreen({ "family.0.name": ["Нэр урт байна."] }, VALUES);
    expect(shown).toEqual({ "family.2.name": ["Нэр урт байна."] });
  });

  it("leaves person and contact paths as they are", () => {
    const shown = errorsOnScreen({ "person.family_name": ["Овог."], "contact.name": ["Нэр."] }, VALUES);
    expect(shown).toEqual({ "person.family_name": ["Овог."], "contact.name": ["Нэр."] });
  });

  it("keeps a path whose row does not exist, so it shows nowhere rather than on the wrong row", () => {
    const shown = errorsOnScreen({ "education.5.org_name": ["Алдаа."] }, VALUES);
    expect(shown).toEqual({ "education.5.org_name": ["Алдаа."] });
  });

  it("joins the messages of two keys that map to one field", () => {
    const shown = errorsOnScreen({ "education.0.org_name": ["A."], "education.0.start_year": ["B."] }, VALUES);
    expect(shown).toEqual({ "education.1.org_name": ["A."], "education.1.start_year": ["B."] });
  });

  it("keeps firstErrorStep on the same step as the server's keys", () => {
    const server = { "education.0.start_year": ["Жил буруу."] };
    expect(firstErrorStep(errorsOnScreen(server, VALUES))).toBe(firstErrorStep(server));
    expect(firstErrorStep(errorsOnScreen(server, VALUES))).toBe(1);
  });
});
