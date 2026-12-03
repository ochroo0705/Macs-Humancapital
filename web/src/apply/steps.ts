// The four steps of the public form and the rules for moving between them. Pure, no React.

export const STEPS = ["person", "education", "family-contact", "check-send"] as const;

// The step that holds an answers_path (person.x, education.N.x, family.N.x, contact.x); -1 for any other path.
const STEP_OF_BLOCK: Record<string, number> = { person: 0, education: 1, family: 2, contact: 2 };

export function stepOfPath(path: string): number {
  return STEP_OF_BLOCK[path.split(".")[0] ?? ""] ?? -1;
}

// The first step that has an error, so the form opens where the employee must look; 0 when there are none.
export function firstErrorStep(errors: Record<string, string[]>): number {
  let first = -1;
  for (const [path, messages] of Object.entries(errors)) {
    const step = stepOfPath(path);
    if (step < 0 || messages.length === 0) continue;
    if (first < 0 || step < first) first = step;
  }
  return first < 0 ? 0 : first;
}

// What Enter does in the form: in a text box or a select, before the last step, it moves to the next step (Send is the
// only submit, so an implicit submit would skip the summary). Anywhere else the browser does its own thing.
export function enterAction(stepIndex: number, lastIndex: number, tagName: string): "next" | "allow" {
  if (tagName !== "INPUT" && tagName !== "SELECT") return "allow";
  if (stepIndex < 0 || stepIndex >= lastIndex) return "allow";
  return "next";
}
