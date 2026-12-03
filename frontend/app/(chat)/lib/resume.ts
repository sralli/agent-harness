import type { ApprovalInterrupt, JsonSchemaObject, QuestionInterrupt, ResumePayload } from "./contract";

export function answerPayload(q: QuestionInterrupt, answer: Record<string, string | number | boolean>): ResumePayload {
  return { kind: "answer", interruptId: q.id, answer };
}

export function approvePayload(a: ApprovalInterrupt): ResumePayload {
  return { kind: "approval", interruptId: a.id, approvalId: a.approvalId, fingerprint: a.fingerprint, decision: "approve" };
}

export function rejectPayload(a: ApprovalInterrupt): ResumePayload {
  return { kind: "approval", interruptId: a.id, approvalId: a.approvalId, fingerprint: a.fingerprint, decision: "reject" };
}

/** An edit never approves: the server cancels this request and issues a fresh one (brief: edits need fresh approval). */
export function editPayload(a: ApprovalInterrupt, recipient: string, args: Record<string, string>): ResumePayload {
  return {
    kind: "approval", interruptId: a.id, approvalId: a.approvalId, fingerprint: a.fingerprint,
    decision: "edit", editedArgs: { recipient, args },
  };
}

export interface QuestionField {
  name: string;
  label: string;
  kind: "text" | "number" | "boolean" | "choice";
  choices: string[];
  required: boolean;
}

/** Build the form fields of a question card from its responseSchema. */
export function fieldsFromSchema(schema: JsonSchemaObject): QuestionField[] {
  const required = new Set(schema.required ?? []);
  return Object.entries(schema.properties).map(([name, p]) => ({
    name,
    label: p.title ?? name,
    kind: p.enum ? "choice" : p.type === "string" ? "text" : p.type === "boolean" ? "boolean" : "number",
    choices: p.enum ?? [],
    required: required.has(name),
  }));
}

/** Turn raw form strings into a typed answer; returns the names of missing required fields instead of guessing values. */
export function buildAnswer(
  fields: QuestionField[],
  raw: Record<string, string>,
): { ok: true; answer: Record<string, string | number | boolean> } | { ok: false; missing: string[] } {
  const answer: Record<string, string | number | boolean> = {};
  const missing: string[] = [];
  for (const f of fields) {
    const v = raw[f.name];
    if (v === undefined || v === "") {
      if (f.kind === "boolean") answer[f.name] = false;
      else if (f.required) missing.push(f.name);
      continue;
    }
    if (f.kind === "number") {
      const n = Number(v);
      if (Number.isNaN(n)) missing.push(f.name);
      else answer[f.name] = n;
    } else if (f.kind === "boolean") answer[f.name] = v === "true";
    else answer[f.name] = v;
  }
  return missing.length > 0 ? { ok: false, missing } : { ok: true, answer };
}
