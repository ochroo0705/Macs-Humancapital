import { describe, expect, it } from "vitest";
import type { CompanyFormOut } from "../../../api/adminCompany";
import { firstErrorSection, valuesOf } from "./companyLogic";

// A small form in the real section order: main, letterhead, contracts, modules.
const FORM: CompanyFormOut = {
  can_change: true,
  has_logo: false,
  is_new: true,
  logo_name: "",
  title: "Байгууллагын тохиргоо",
  modules: [
    { description: "", effects: [], key: "slots", label: "Орон тоо", on: true },
    { description: "", effects: [], key: "recruitment", label: "Сонгон шалгаруулалт", on: false },
  ],
  sections: [
    {
      key: "main",
      title: "",
      description: "",
      fields: [
        { name: "name", kind: "text", label: "Нэр", help: "", required: true, min: null, max: null, choices: [], value: "MACS" },
        { name: "director_name", kind: "text", label: "Захирал", help: "", required: false, min: null, max: null, choices: [], value: "" },
      ],
    },
    {
      key: "letterhead",
      title: "Бланк",
      description: "",
      fields: [
        { name: "letterhead_logo", kind: "file", label: "Лого", help: "", required: false, min: null, max: null, choices: [], value: "" },
        { name: "letterhead_lines", kind: "textarea", label: "Мөр", help: "", required: false, min: null, max: null, choices: [], value: "{company_name}" },
      ],
    },
    {
      key: "contracts",
      title: "Гэрээ",
      description: "",
      fields: [
        { name: "soon_days", kind: "number", label: "Хугацаа", help: "", required: true, min: 1, max: 365, choices: [], value: "30" },
      ],
    },
    {
      key: "modules",
      title: "Модулиуд",
      description: "",
      fields: [
        { name: "module_slots", kind: "checkbox", label: "Орон тоо", help: "", required: false, min: null, max: null, choices: [], value: true },
        { name: "module_recruitment", kind: "checkbox", label: "Сонгон", help: "", required: false, min: null, max: null, choices: [], value: false },
      ],
    },
  ],
};

describe("valuesOf", () => {
  it("has every field's value and module_<key> from the modules list", () => {
    const values = valuesOf(FORM);
    expect(values.name).toBe("MACS");
    expect(values.soon_days).toBe("30");
    expect(values.module_slots).toBe(true);
    expect(values.module_recruitment).toBe(false);
  });
});

describe("firstErrorSection", () => {
  it("is null when there are no errors", () => {
    expect(firstErrorSection(FORM, {})).toBeNull();
    expect(firstErrorSection(FORM, { name: [] })).toBeNull();
  });

  it("maps letterhead_logo to letterhead and module_slots to modules", () => {
    expect(firstErrorSection(FORM, { letterhead_logo: ["Том файл"] })).toBe("letterhead");
    expect(firstErrorSection(FORM, { module_slots: ["Буруу"] })).toBe("modules");
  });

  it("returns the earlier section when two have errors", () => {
    expect(firstErrorSection(FORM, { module_slots: ["a"], soon_days: ["b"] })).toBe("contracts");
    expect(firstErrorSection(FORM, { soon_days: ["b"], name: ["c"] })).toBe("main");
  });

  it("skips a stray key that no section shows: it is not returned as a section", () => {
    // Stray keys have no section to scroll to, so they are skipped and the page shows them as a form message.
    expect(firstErrorSection(FORM, { no_such_field: ["x"] })).toBeNull();
    expect(firstErrorSection(FORM, { no_such_field: ["x"], soon_days: ["y"] })).toBe("contracts");
  });
});
