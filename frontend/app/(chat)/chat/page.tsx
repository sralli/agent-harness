"use client";
import { useEffect, useMemo, useState } from "react";
import { ApprovalCard } from "../../../components/cards/ApprovalCard";
import { QuestionCard } from "../../../components/cards/QuestionCard";
import { AgUiClient } from "../lib/client";
import { API_BASE, getToken, sessionStore } from "../lib/browser";
import { initialState, type ChatState } from "../lib/chatState";
import { ChatController } from "../lib/controller";

export default function ChatPage() {
  const controller = useMemo(
    () => new ChatController(new AgUiClient(API_BASE, (i, init) => fetch(i, init), getToken), sessionStore, () => crypto.randomUUID()),
    [],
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
    <main>
      <header>
        <h1>Chat</h1>
        {state.agent && <span aria-label="Agent">Agent: {state.agent}</span>}
      </header>
      <ol aria-label="Messages">
        {state.messages.map((m) => <li key={m.id}><strong>{m.role}:</strong> {m.content}</li>)}
      </ol>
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
  );
}
