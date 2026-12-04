"use client";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { ApprovalCard } from "../../../components/cards/ApprovalCard";
import { CompetitorTable, RecommendationTable } from "../../../components/cards/DataTable";
import { QuestionCard } from "../../../components/cards/QuestionCard";
import { approvalFacts, replacesReply, turnCards } from "../../../components/cards/scenarios";
import { TurnCards } from "../../../components/cards/TurnCards";
import { OutputChips } from "../../../components/chat/OutputChips";
import { RunTimeline } from "../../../components/chat/RunTimeline";
import { TrackerView, useTrackerState, type InspectorTab } from "../../../components/tracker/Tracker";
import { humanizeKind } from "../../../components/tracker/model";
import { TrackerController } from "../../../components/tracker/controller";
import { ChatEventSource } from "../../../components/tracker/chatEventSource";
import { AgUiClient } from "../lib/client";
import { API_BASE, getToken, sessionStore } from "../lib/browser";
import { exchanges, initialState, recheckOff, type ChatState, type Exchange } from "../lib/chatState";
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
  const [tab, setTab] = useState<InspectorTab>("plan");
  const [focusId, setFocusId] = useState<string | null>(null);
  const inspector = useTrackerState(tracker, state.runId);
  const recheck = () => void controller.send("/recheck");
  const openOutput = (id: string | null) => { setTab("outputs"); setFocusId(id); };

  useEffect(() => {
    const off = controller.subscribe(setState);
    void controller.restore();
    return off;
  }, [controller]);

  const p = state.pending;
  const list = exchanges(state);
  const owner = list.findLastIndex((x) => x.turn?.runId === state.runId); // the turn the open card belongs to
  const card = (
    <>
      {p?.type === "question" && <QuestionCard q={p} onAnswer={(a) => void controller.answer(p, a)} />}
      {p?.type === "approval" && (
        <ApprovalCard a={p} {...approvalFacts(inspector, p)} onApprove={() => void controller.approve(p)} onReject={() => void controller.reject(p)} onEdit={(r, a) => void controller.edit(p, r, a)} />
      )}
    </>
  );
  return (
    <div className="mx-auto grid min-h-screen max-w-7xl grid-cols-1 gap-6 p-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] lg:items-start">
      <main className="flex min-w-0 flex-col gap-4 lg:self-stretch">
        <header className="flex items-center justify-between border-b border-slate-200 pb-3">
          <h1 className="text-lg font-semibold">Chat</h1>
          {state.agent && <span aria-label="Agent" className="rounded-md bg-slate-100 px-2 py-1 text-xs font-medium text-slate-700">Agent: {state.agent}</span>}
        </header>
        <ol aria-label="Messages" className="space-y-4">
          {list.map((x, i) => <ExchangeView key={x.user?.id ?? i} x={x} running={state.running} busy={recheckOff(state)} runId={state.runId} onOpen={openOutput} onRecheck={recheck}>{i === owner ? card : null}</ExchangeView>)}
        </ol>
        {owner < 0 && card}
        {state.error && <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{state.error}</p>}
        <form className="sticky bottom-0 z-10 -mx-4 mt-auto flex gap-2 border-t border-slate-300 bg-white px-4 py-3 shadow-[0_-6px_10px_-8px_rgba(15,23,42,0.35)]" onSubmit={(e) => { e.preventDefault(); const t = text; setText(""); void controller.send(t); }}>
          <input className={input} value={text} onChange={(e) => setText(e.target.value)} aria-label="Message" placeholder="Ask the agent…" disabled={state.running || p !== null} />
          <button className={btnPrimary} type="submit" disabled={state.running || p !== null || text === ""}>Send</button>
        </form>
      </main>
      <TrackerView state={inspector} tab={tab} focusId={focusId} running={recheckOff(state)} onTab={setTab} onClaim={(id) => tracker.openClaim(id)} onRecheck={recheck} />
    </div>
  );
}

function ExchangeView({ x, running, busy, runId, onOpen, onRecheck, children }: { x: Exchange; running: boolean; busy: boolean; runId: string | null; onOpen: (id: string | null) => void; onRecheck: () => void; children?: ReactNode }) {
  const live = running && x.turn !== null && x.turn.runId === runId;
  const cards = x.turn ? turnCards(x.turn.tracker) : [];
  const route = x.turn?.tracker.route ?? null;
  return (
    <li className="space-y-2">
      {x.user && <p className="ml-auto max-w-[85%] rounded-lg bg-slate-900 px-3 py-2 text-sm text-white">{x.user.content}</p>}
      {route && <p className="text-xs text-slate-500">Routed to {humanizeKind(route.agent)} agent{route.reason ? `: ${route.reason}` : ""}</p>}
      {x.turn && <RunTimeline tracker={x.turn.tracker} running={live} />}
      {x.turn?.competitors && <CompetitorTable data={x.turn.competitors} />}
      {x.turn?.recommendations && <RecommendationTable data={x.turn.recommendations} />}
      {!replacesReply(cards) && x.replies.map((m) => <p key={m.id} className="max-w-[85%] rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900">{m.content}</p>)}
      {x.turn && <OutputChips tracker={x.turn.tracker} onOpen={onOpen} />}
      <TurnCards cards={cards} running={busy} onRecheck={onRecheck} />
      {children}
    </li>
  );
}
