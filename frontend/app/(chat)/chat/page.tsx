"use client";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ArtifactViewer } from "../../../components/artifacts/ArtifactViewer";
import { useArtifactViewer } from "../../../components/artifacts/useArtifactViewer";
import { ApprovalCard } from "../../../components/cards/ApprovalCard";
import { beginEdit, editedNote, endEdit, idleFlow, type EditFlow } from "../../../components/cards/approvalEdit";
import { CompetitorTable, RecommendationTable } from "../../../components/cards/DataTable";
import { QuestionCard } from "../../../components/cards/QuestionCard";
import { approvalFacts, replacesReply, turnCards } from "../../../components/cards/scenarios";
import { TurnCards } from "../../../components/cards/TurnCards";
import { CapabilitiesCard } from "../../../components/report/CapabilitiesCard";
import { ReportCard } from "../../../components/report/ReportCard";
import type { Capabilities, ReportSource, SourceAction } from "../../../components/report/model";
import { OutputChips } from "../../../components/chat/OutputChips";
import { RunTimeline } from "../../../components/chat/RunTimeline";
import { needsRecheck } from "../../../components/tracker/views";
import type { ArtifactTarget } from "../../../components/artifacts/open";
import type { WhyPick } from "../../../components/tracker/why";
import { TrackerView, useTrackerState, type InspectorTab } from "../../../components/tracker/Tracker";
import { humanizeKind } from "../../../components/tracker/model";
import { TrackerController } from "../../../components/tracker/controller";
import { ChatEventSource } from "../../../components/tracker/chatEventSource";
import type { ApprovalInterrupt } from "../lib/contract";
import { AgUiClient } from "../lib/client";
import { API_BASE, getToken, sessionStore } from "../lib/browser";
import { exchanges, initialState, recheckOff, type ChatState, type Exchange } from "../lib/chatState";
import { btnGhost, btnPrimary, input } from "../../../components/ui";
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
  const [pick, setPick] = useState<WhyPick | null>(null);
  const [details, setDetails] = useState(false); // narrow screens: the run details are folded away until asked for
  const [welcome, setWelcome] = useState<Capabilities | null>(null); // the empty chat shows what the agents can do
  const [flow, setFlow] = useState<EditFlow>(idleFlow);
  const flowRef = useRef<EditFlow>(idleFlow); // the guard against a second submit before the first re-renders
  const load = useMemo(() => (t: { id: string; version: number | null }) => client.artifact(t.id, t.version), [client]);
  const viewer = useArtifactViewer(load);
  const inspector = useTrackerState(tracker, state.runId);
  const recheck = () => void controller.send("/recheck");
  const openOutput = (id: string | null) => { setTab("outputs"); setFocusId(id); setDetails(true); };
  /** A saved artifact's name, from any turn: research chips point at work an earlier run saved. */
  const nameOf = (id: string, version: number): string | null => {
    for (const t of state.turns) { const n = t.tracker.saved[`${id}@${version}`]?.name; if (n) return n; }
    return null;
  };
  const openWhy = (next: WhyPick | null) => { tracker.openClaim(null); setPick(next); if (next) setDetails(true); };
  const openClaim = (id: string | null) => { setPick(null); tracker.openClaim(id); };
  const edit = (a: ApprovalInterrupt, recipient: string, args: Record<string, string>) => {
    const next = beginEdit(flowRef.current, a.approvalId);
    if (next === null) return;
    flowRef.current = next;
    setFlow(next);
    void controller.edit(a, recipient, args).finally(() => { flowRef.current = endEdit(flowRef.current); setFlow(flowRef.current); });
  };

  useEffect(() => {
    let live = true;
    client.agents().then((c) => { if (live) setWelcome(c); }, () => undefined); // no welcome card is better than a broken page
    return () => { live = false; };
  }, [client]);

  useEffect(() => {
    const off = controller.subscribe(setState);
    void controller.restore();
    return off;
  }, [controller]);

  const p = state.pending;
  const blocked = state.running || p !== null;
  const send = (prompt: string) => void controller.send(prompt);
  const openSource = (a: SourceAction, s: ReportSource) => (a.kind === "artifact" ? viewer.open({ id: a.id, version: a.version }) : openWhy({ title: `Source ${s.id}`, ids: [s.id] }));
  const list = exchanges(state);
  const rechecked = state.turns.some((t) => t.tracker.changeResult !== null);
  const owner = list.findLastIndex((x) => x.turn?.runId === state.runId); // the turn the open card belongs to
  const card = (
    <>
      {p?.type === "question" && <QuestionCard q={p} onAnswer={(a) => void controller.answer(p, a)} />}
      {p?.type === "approval" && (
        <ApprovalCard key={p.approvalId} a={p} {...approvalFacts(inspector, p)} sending={flow.sending} note={editedNote(flow, p.approvalId)} onApprove={() => void controller.approve(p)} onReject={() => void controller.reject(p)} onEdit={(r, a) => edit(p, r, a)} />
      )}
    </>
  );
  return (
    <div className="mx-auto grid min-h-screen max-w-7xl grid-cols-1 gap-6 p-4 max-lg:pb-28 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] lg:items-start">
      <main className="flex min-w-0 flex-col gap-4 lg:self-stretch">
        <header className="flex items-center justify-between border-b border-slate-200 pb-3">
          <h1 className="text-lg font-semibold">Chat</h1>
          <div className="flex items-center gap-2">
            {state.agent && <span aria-label="Agent" className="rounded-md bg-slate-100 px-2 py-1 text-xs font-medium text-slate-700">Agent: {state.agent}</span>}
            <button type="button" aria-expanded={details} onClick={() => setDetails(!details)} className={`${btnGhost} lg:hidden`}>{details ? "Hide run details" : "Show run details"}</button>
          </div>
        </header>
        <ol aria-label="Messages" className="space-y-4">
          {list.map((x, i) => <ExchangeView key={x.user?.id ?? i} x={x} running={state.running} busy={recheckOff(state)} runId={state.runId} onOpen={openOutput} onRecheck={recheck} onPick={openWhy} onArtifact={viewer.open} nameOf={nameOf} locked={blocked} onSend={send} onSource={openSource} stale={needsRecheck(inspector)} rechecked={rechecked}>{i === owner ? card : null}</ExchangeView>)}
        </ol>
        {list.length === 0 && welcome && <CapabilitiesCard data={welcome} disabled={blocked} onSend={send} />}
        {owner < 0 && card}
        {state.error && <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{state.error}</p>}
        <form className="flex gap-2 border-t border-slate-300 bg-white px-4 py-3 shadow-[0_-6px_10px_-8px_rgba(15,23,42,0.35)] max-lg:fixed max-lg:inset-x-0 max-lg:bottom-0 max-lg:z-30 lg:sticky lg:bottom-0 lg:z-10 lg:-mx-4 lg:mt-auto" onSubmit={(e) => { e.preventDefault(); const t = text; setText(""); void controller.send(t); }}>
          <input className={input} value={text} onChange={(e) => setText(e.target.value)} aria-label="Message" placeholder="Ask the agent…" disabled={state.running || p !== null} />
          <button className={btnPrimary} type="submit" disabled={state.running || p !== null || text === ""}>Send</button>
        </form>
      </main>
      <TrackerView state={inspector} tab={tab} focusId={focusId} pick={pick} className={details ? "" : "max-lg:hidden"} running={recheckOff(state)} onTab={setTab} onClaim={openClaim} onRecheck={recheck} onArtifact={viewer.open} />
      {viewer.state && <ArtifactViewer {...viewer.state} onClose={viewer.close} onOpen={viewer.open} />}
    </div>
  );
}

function ExchangeView({ x, running, busy, runId, stale, rechecked, locked, onSend, onSource, onOpen, onRecheck, onPick, onArtifact, nameOf, children }: { x: Exchange; locked: boolean; onSend: (prompt: string) => void; onSource: (a: SourceAction, s: ReportSource) => void; running: boolean; busy: boolean; runId: string | null; stale: boolean; rechecked: boolean; onOpen: (id: string | null) => void; onRecheck: () => void; onPick: (p: WhyPick) => void; onArtifact: (t: ArtifactTarget) => void; nameOf: (id: string, version: number) => string | null; children?: ReactNode }) {
  const live = running && x.turn !== null && x.turn.runId === runId;
  const cards = x.turn ? turnCards(x.turn.tracker) : [];
  const route = x.turn?.tracker.route ?? null;
  return (
    <li className="space-y-2">
      {x.user && <p className="ml-auto max-w-[85%] rounded-lg bg-slate-900 px-3 py-2 text-sm text-white">{x.user.content}</p>}
      {route && <p className="text-xs text-slate-500">Routed to {humanizeKind(route.agent)} agent{route.reason ? `: ${route.reason}` : ""}</p>}
      {x.turn && <RunTimeline tracker={x.turn.tracker} running={live} />}
      {x.turn?.competitors && <CompetitorTable data={x.turn.competitors} />}
      {x.turn?.recommendations && <RecommendationTable data={x.turn.recommendations} onPick={onPick} onArtifact={onArtifact} nameOf={nameOf} />}
      {x.turn?.report && <ReportCard report={x.turn.report} disabled={locked} onSend={onSend} onSource={onSource} />}
      {!replacesReply(cards) && x.replies.map((m) => <p key={m.id} className="max-w-[85%] rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900">{m.content}</p>)}
      {x.turn?.capabilities && <CapabilitiesCard data={x.turn.capabilities} disabled={locked} onSend={onSend} />}
      {x.turn && <OutputChips tracker={x.turn.tracker} onOpen={onOpen} onArtifact={onArtifact} />}
      <TurnCards cards={cards} running={busy} stale={stale} rechecked={rechecked} onRecheck={onRecheck} />
      {children}
    </li>
  );
}
