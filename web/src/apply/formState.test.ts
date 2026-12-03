import { describe, expect, it } from "vitest";
import {
  blankRow,
  canAddRow,
  draftOnly,
  initialValues,
  nextRowIndex,
  reducer,
  sendEnabled,
  summaryOf,
  toAnswers,
  type ApplyFieldOut,
  type ApplyPageOut,
  type FormValues,
} from "./formState";
import { enterAction, firstErrorStep, STEPS } from "./steps";

function field(
  path: string,
  label: string,
  value = "",
  choices: { value: string; label: string }[] | null = null,
): ApplyFieldOut {
  return {
    name: path.replace(/\./g, "-"),
    answers_path: path,
    label,
    required: false,
    input_type: "text",
    value,
    max_length: null,
    choices,
    errors: [],
  };
}

const VALUES: FormValues = {
  person: { family_name: "Бат", given_name: "" },
  contact: { contact_type: "", name: "Оюун", relative: "", value: "99112233" },
  education: [{ org_name: "A" }, { org_name: "  " }, { org_name: "C" }],
  family: [{ relation: "2" }],
};

describe("row and send rules", () => {
  it("the next row index is one more than the highest index in use, 0 when there are none", () => {
    expect(nextRowIndex([])).toBe(0);
    expect(nextRowIndex([0, 1, 2])).toBe(3);
    expect(nextRowIndex([0, 4])).toBe(5);
    expect(nextRowIndex([NaN, 2])).toBe(3);
  });

  it("a row can be added only below the cap", () => {
    expect(canAddRow(9, 10)).toBe(true);
    expect(canAddRow(10, 10)).toBe(false);
    expect(canAddRow(0, 20)).toBe(true);
    expect(canAddRow(20, 20)).toBe(false);
  });

  it("send is enabled only when both ticks are on", () => {
    expect(sendEnabled(true, true)).toBe(true);
    expect(sendEnabled(true, false)).toBe(false);
    expect(sendEnabled(false, true)).toBe(false);
    expect(sendEnabled(false, false)).toBe(false);
    expect(sendEnabled(undefined, undefined)).toBe(false);
  });

  it("the draft leaves out the photo and both ticks, and keeps the text fields", () => {
    const kept = draftOnly({
      csrfmiddlewaretoken: "t",
      "person-given_name": "Сараа",
      photo: "x.png",
      agreed_correct: "1",
      consent: "1",
    });
    expect(Object.keys(kept).sort()).toEqual(["csrfmiddlewaretoken", "person-given_name"]);
  });

  it("Enter in a text box or select moves to the next step before the last one", () => {
    expect(enterAction(0, 3, "INPUT")).toBe("next");
    expect(enterAction(2, 3, "INPUT")).toBe("next");
    expect(enterAction(1, 3, "SELECT")).toBe("next");
  });

  it("Enter on the last step, in a textarea, a button or a link is left to the browser", () => {
    expect(enterAction(3, 3, "INPUT")).toBe("allow");
    expect(enterAction(3, 3, "SELECT")).toBe("allow");
    expect(enterAction(0, 3, "TEXTAREA")).toBe("allow");
    expect(enterAction(0, 3, "BUTTON")).toBe("allow");
    expect(enterAction(0, 3, "A")).toBe("allow");
  });

  it("the four steps are in the order of the desktop form", () => {
    expect([...STEPS]).toEqual(["person", "education", "family-contact", "check-send"]);
  });
});

describe("answers and errors", () => {
  it("toAnswers drops blank rows and keeps the order", () => {
    const answers = toAnswers(VALUES);
    expect(answers.education).toEqual([{ org_name: "A" }, { org_name: "C" }]);
    expect(answers.family).toEqual([{ relation: "2" }]);
    expect(answers.person).toEqual(VALUES.person);
    expect(answers.contact).toEqual(VALUES.contact);
  });

  it("firstErrorStep maps person, education.2 and contact paths to their steps", () => {
    expect(firstErrorStep({ "person.register_no": ["x"] })).toBe(0);
    expect(firstErrorStep({ "education.2.org_name": ["x"] })).toBe(1);
    expect(firstErrorStep({ "contact.value": ["x"] })).toBe(2);
    expect(firstErrorStep({ "family.0.phone": ["x"], "education.3.org_name": ["x"] })).toBe(1);
    expect(firstErrorStep({})).toBe(0);
    expect(firstErrorStep({ answers: ["x"] })).toBe(0);
  });

  it("summaryOf shows choice labels, skips empty values and groups by block", () => {
    const fields = {
      person: [
        field("person.family_name", "Овог"),
        field("person.given_name", "Нэр"),
        field("person.gender", "Хүйс", "", [
          { value: "", label: "" },
          { value: "1", label: "Эрэгтэй" },
        ]),
      ],
      education: [field("education.0.org_name", "Сургууль")],
      family: [field("family.0.relation", "Хамаарал", "", [{ value: "2", label: "Эхнэр" }])],
      contact: [field("contact.value", "Утас"), field("contact.name", "Нэр")],
    };
    const values: FormValues = {
      person: { family_name: "Бат", given_name: "", gender: "1" },
      contact: { value: "99112233", name: "" },
      education: [{ org_name: "" }, { org_name: "Их сургууль" }],
      family: [{ relation: "2" }],
    };
    expect(summaryOf(values, fields)).toEqual([
      {
        title: "Хувийн мэдээлэл",
        items: [
          { label: "Овог", value: "Бат" },
          { label: "Хүйс", value: "Эрэгтэй" },
        ],
      },
      { title: "Боловсрол 2", items: [{ label: "Сургууль", value: "Их сургууль" }] },
      { title: "Гэр бүлийн гишүүн 1", items: [{ label: "Хамаарал", value: "Эхнэр" }] },
      { title: "Яаралтай үед холбогдох хүн", items: [{ label: "Утас", value: "99112233" }] },
    ]);
  });
});

describe("reducer and page values", () => {
  it("set writes a person or contact value and a row value by its answers_path", () => {
    const next = reducer(VALUES, { type: "set", path: "person.given_name", value: "Сараа" });
    expect(next.person.given_name).toBe("Сараа");
    const row = reducer(VALUES, { type: "set", path: "education.2.org_name", value: "D" });
    expect(row.education[2]).toEqual({ org_name: "D" });
    expect(VALUES.education[2]).toEqual({ org_name: "C" });
    expect(reducer(VALUES, { type: "set", path: "education.9.org_name", value: "x" })).toBe(VALUES);
  });

  it("addRow and removeRow change one list, and replaceAll takes the whole set", () => {
    const withRow = reducer(VALUES, { type: "addRow", section: "family", row: { relation: "" } });
    expect(withRow.family).toHaveLength(2);
    const removed = reducer(withRow, { type: "removeRow", section: "education", index: 0 });
    expect(removed.education.map((row) => row.org_name)).toEqual(["  ", "C"]);
    const replaced = reducer(VALUES, { type: "replaceAll", values: removed });
    expect(replaced).toEqual(removed);
    expect(replaced.education.map((row) => row.org_name)).toEqual(["  ", "C"]);
    expect(replaced.person).toEqual(VALUES.person);
    expect(replaced).not.toBe(VALUES);
    expect(replaced.education).not.toEqual(VALUES.education);
  });

  it("initialValues and blankRow read the page's fields by their answers_path", () => {
    const page = {
      person_fields: [field("person.family_name", "Овог", "Бат")],
      contact_fields: [field("contact.value", "Утас", "99112233")],
      education_rows: [{ index: 0, fields: [field("education.0.org_name", "Сургууль", "A")] }],
      family_rows: [],
      education_template: { index: "__i__", fields: [field("education.__i__.org_name", "Сургууль")] },
    } as unknown as ApplyPageOut;
    expect(initialValues(page)).toEqual({
      person: { family_name: "Бат" },
      contact: { value: "99112233" },
      education: [{ org_name: "A" }],
      family: [],
    });
    expect(blankRow(page.education_template.fields)).toEqual({ org_name: "" });
  });
});
