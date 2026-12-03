"use client";
import { useEffect, useMemo, useState } from "react";
import { ApprovalCard } from "../../../components/cards/ApprovalCard";
import { CompetitorTable } from "../../../components/cards/DataTable";
import { QuestionCard } from "../../../components/cards/QuestionCard";
import { Tracker } from "../../../components/tracker/Tracker";
import { TrackerController } from "../../../components/tracker/controller";
import { ChatEventSource } from "../../../components/tracker/chatEventSource";
import { AgUiClient } from "../lib/client";
import { API_BASE, getToken, sessionStore } from "../lib/browser";
import { initialState, type ChatState } from "../lib/chatState";
import { btnPrimary, input } from "../../../components/ui";
import { ChatController } from "../lib/controller";

export default function ChatPage() {
  const client = useMemo(() => new AgUiClient(API_BASE, (i, init) => fetch(i, init), getToken), []);
  const controller = useMemo(() => new ChatController(client, sessionStore, () => crypto.randomUUID()), [client]);
  const tracker = useMemo(
    () => new TrackerController(new ChatEventSource((id) => client.history(id), (fn) => controller.observe(fn))),
    [client, controller],
  );
  const [state, setState] = useState<ChatState>(initialState);
  const [text, setText] = useState("");

  useEffect(() => {
    const off = controller.subscribe(setState);
    void controller.restore();
    return off;
  }, [controller]);

  const p = state.pending;
  return (
    <div className="mx-auto grid min-h-screen max-w-7xl grid-cols-1 gap-6 p-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <main className="flex min-w-0 flex-col gap-4">
        <header className="flex items-center justify-between border-b border-slate-200 pb-3">
          <h1 className="text-lg font-semibold">Chat</h1>
          {state.agent && <span aria-label="Agent" className="rounded-md bg-slate-100 px-2 py-1 text-xs font-medium text-slate-700">Agent: {state.agent}</span>}
        </header>
        <ol aria-label="Messages" className="space-y-2">
          {state.messages.map((m) => (
            <li key={m.id} className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${m.role === "user" ? "ml-auto bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-900"}`}>
              <strong className="mr-1 text-xs uppercase tracking-wide opacity-70">{m.role}:</strong> {m.content}
            </li>
          ))}
        </ol>
        {state.competitors && <CompetitorTable data={state.competitors} />}
        {state.error && <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{state.error}</p>}
        {p?.type === "question" && <QuestionCard q={p} onAnswer={(a) => void controller.answer(p, a)} />}
        {p?.type === "approval" && (
          <ApprovalCard a={p} onApprove={() => void controller.approve(p)} onReject={() => void controller.reject(p)} onEdit={(r, a) => void controller.edit(p, r, a)} />
        )}
        <form className="sticky bottom-0 flex gap-2 border-t border-slate-200 bg-white py-3" onSubmit={(e) => { e.preventDefault(); const t = text; setText(""); void controller.send(t); }}>
          <input className={input} value={text} onChange={(e) => setText(e.target.value)} aria-label="Message" placeholder="Ask the agent…" disabled={state.running || p !== null} />
          <button className={btnPrimary} type="submit" disabled={state.running || p !== null || text === ""}>Send</button>
        </form>
      </main>
      <Tracker controller={tracker} runId={state.runId} />
    </div>
  );
}
