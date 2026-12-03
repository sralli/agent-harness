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
    <div style={{ display: "flex", gap: "1rem" }}>
    <main style={{ flex: 1 }}>
      <header>
        <h1>Chat</h1>
        {state.agent && <span aria-label="Agent">Agent: {state.agent}</span>}
      </header>
      <ol aria-label="Messages">
        {state.messages.map((m) => <li key={m.id}><strong>{m.role}:</strong> {m.content}</li>)}
      </ol>
      {state.competitors && <CompetitorTable data={state.competitors} />}
      {state.error && <p role="alert">{state.error}</p>}
      {p?.type === "question" && <QuestionCard q={p} onAnswer={(a) => void controller.answer(p, a)} />}
      {p?.type === "approval" && (
        <ApprovalCard a={p} onApprove={() => void controller.approve(p)} onReject={() => void controller.reject(p)} onEdit={(r, a) => void controller.edit(p, r, a)} />
      )}
      <form onSubmit={(e) => { e.preventDefault(); const t = text; setText(""); void controller.send(t); }}>
        <input value={text} onChange={(e) => setText(e.target.value)} aria-label="Message" disabled={state.running || p !== null} />
        <button type="submit" disabled={state.running || p !== null || text === ""}>Send</button>
      </form>
    </main>
    <Tracker controller={tracker} runId={state.runId} />
    </div>
  );
}
