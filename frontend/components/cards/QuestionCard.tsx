"use client";
import { useState } from "react";
import type { QuestionInterrupt } from "../../app/(chat)/lib/contract";
import { buildAnswer, fieldsFromSchema } from "../../app/(chat)/lib/resume";

export function QuestionCard({ q, onAnswer }: { q: QuestionInterrupt; onAnswer: (a: Record<string, string | number | boolean>) => void }) {
  const fields = fieldsFromSchema(q.responseSchema);
  const [raw, setRaw] = useState<Record<string, string>>({});
  const [missing, setMissing] = useState<string[]>([]);
  return (
    <form
      aria-label="Question"
      onSubmit={(e) => {
        e.preventDefault();
        const r = buildAnswer(fields, raw);
        if (r.ok) onAnswer(r.answer);
        else setMissing(r.missing);
      }}
    >
      <p>{q.question}</p>
      {fields.map((f) => (
        <label key={f.name} style={{ display: "block" }}>
          {f.label}
          {f.kind === "choice" ? (
            <select value={raw[f.name] ?? ""} onChange={(e) => setRaw({ ...raw, [f.name]: e.target.value })}>
              <option value="">Choose…</option>
              {f.choices.map((c) => <option key={c}>{c}</option>)}
            </select>
          ) : f.kind === "boolean" ? (
            <input type="checkbox" onChange={(e) => setRaw({ ...raw, [f.name]: String(e.target.checked) })} />
          ) : (
            <input type={f.kind === "number" ? "number" : "text"} value={raw[f.name] ?? ""} onChange={(e) => setRaw({ ...raw, [f.name]: e.target.value })} />
          )}
          {missing.includes(f.name) && <span role="alert"> required</span>}
        </label>
      ))}
      <button type="submit">Answer</button>
    </form>
  );
}
