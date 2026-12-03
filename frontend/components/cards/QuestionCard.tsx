"use client";
import { useState } from "react";
import type { QuestionInterrupt } from "../../app/(chat)/lib/contract";
import { buildAnswer, fieldsFromSchema } from "../../app/(chat)/lib/resume";
import { btnPrimary, input } from "../ui";

export function QuestionCard({ q, onAnswer }: { q: QuestionInterrupt; onAnswer: (a: Record<string, string | number | boolean>) => void }) {
  const fields = fieldsFromSchema(q.responseSchema);
  const [raw, setRaw] = useState<Record<string, string>>({});
  const [missing, setMissing] = useState<string[]>([]);
  return (
    <form
      aria-label="Question"
      className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
      onSubmit={(e) => {
        e.preventDefault();
        const r = buildAnswer(fields, raw);
        if (r.ok) onAnswer(r.answer);
        else setMissing(r.missing);
      }}
    >
      <p className="text-sm font-semibold text-slate-900">{q.question}</p>
      {fields.map((f) => (
        <label key={f.name} className="block text-sm text-slate-700">
          <span className="mb-1 block font-medium">{f.label}</span>
          {f.kind === "choice" ? (
            <select className={input} value={raw[f.name] ?? ""} onChange={(e) => setRaw({ ...raw, [f.name]: e.target.value })}>
              <option value="">Choose…</option>
              {f.choices.map((c) => <option key={c}>{c}</option>)}
            </select>
          ) : f.kind === "boolean" ? (
            <input type="checkbox" onChange={(e) => setRaw({ ...raw, [f.name]: String(e.target.checked) })} />
          ) : (
            <input className={input} type={f.kind === "number" ? "number" : "text"} value={raw[f.name] ?? ""} onChange={(e) => setRaw({ ...raw, [f.name]: e.target.value })} />
          )}
          {missing.includes(f.name) && <span role="alert" className="text-xs text-red-700">required</span>}
        </label>
      ))}
      <button type="submit" className={btnPrimary}>Answer</button>
    </form>
  );
}
