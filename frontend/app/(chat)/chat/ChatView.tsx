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
import { DocumentCards } from "../../../components/documents/DocumentCards";
import type { DocCard } from "../../../components/documents/model";
import { citedFindings, sourceUrls, type Capabilities, type ReportSource, type SourceAction } from "../../../components/report/model";
import { Composer } from "../../../components/chat/Composer";
import { FollowUps } from "../../../components/chat/FollowUps";
import { AssistantMessage, UserMessage } from "../../../components/chat/Message";
import type { Cites } from "../../../components/chat/Markdown";
import { OutputChips } from "../../../components/chat/OutputChips";
import { handledBy, RunTimeline } from "../../../components/chat/RunTimeline";
import { ScrollToLatest } from "../../../components/chat/ScrollToLatest";
import { needsRecheck } from "../../../components/tracker/views";
import type { ArtifactTarget } from "../../../components/artifacts/open";
import type { WhyPick } from "../../../components/tracker/why";
import { TrackerView, useTrackerState, type InspectorTab } from "../../../components/tracker/Tracker";
import { emptyTracker } from "../../../components/tracker/model";
import { TrackerController } from "../../../components/tracker/controller";
import { ChatEventSource } from "../../../components/tracker/chatEventSource";
import type { ApprovalInterrupt } from "../lib/contract";
import { saveText } from "../lib/browser";
import { HttpError } from "../lib/client";
import { useShell } from "../../../components/threads/Shell";
import { Menu } from "../../../components/icons";
import { exchanges, initialState, recheckOff, type ChatState, type Exchange } from "../lib/chatState";
import { btnGhost } from "../../../components/ui";
import { ChatController } from "../lib/controller";
import { useStickToBottom } from "../lib/useStickToBottom";

const NO_URLS: ReadonlySet<string> = new Set();

export function ChatView({ threadId }: { threadId: string }) {
  const shell = useShell();
  const client = shell.client;
  const controller = useMemo(() => new ChatController(client, () => crypto.randomUUID(), (run) => { requestAnimationFrame(run); }), [client]);
  const tracker = useMemo(
    () => new TrackerController(new ChatEventSource((id) => client.history(id), (fn) => controller.observe(fn))),
    [client, controller],
  );
  const [state, setState] = useState<ChatState>(initialState);
  const [text, setText] = useState("");
  const [focusTick, setFocusTick] = useState(0);
  const [tab, setTab] = useState<InspectorTab>("plan");
  const [focusId, setFocusId] = useState<string | null>(null);
  const [pick, setPick] = useState<WhyPick | null>(null);
  const [details, setDetails] = useState(false); // narrow screens: the run details replace the chat until asked for
  const [welcome, setWelcome] = useState<Capabilities | null>(null); // the empty chat shows what the agents can do
  const [notice, setNotice] = useState<string | null>(null); // a download that failed says so
  const [flow, setFlow] = useState<EditFlow>(idleFlow);
  const flowRef = useRef<EditFlow>(idleFlow); // the guard against a second submit before the first re-renders
  const scroller = useRef<HTMLDivElement>(null);
  const load = useMemo(() => (t: { id: string; version: number | null }) => client.artifact(t.id, t.version), [client]);
  const viewer = useArtifactViewer(load);
  const inspector = useTrackerState(tracker, state.runId);
  const list = exchanges(state);
  const { showLatest, toLatest } = useStickToBottom(scroller, [state, list.length]);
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

  const [loadState, setLoadState] = useState<"loading" | "ready" | "missing" | "failed">("loading");
  useEffect(() => { // the address names the chat: show everything it holds, then follow it while it works in the background
    const off = controller.subscribe(setState);
    let live = true;
    let timer: number | undefined;
    const open = async () => {
      try {
        const status = await controller.open(threadId);
        if (!live) return;
        setLoadState("ready");
        if (status === "running") timer = window.setTimeout(() => { if (live && !controller.snapshot.running) void open(); }, 2000);
      } catch (err) {
        if (live) setLoadState(err instanceof HttpError && err.status === 404 ? "missing" : "failed");
      }
    };
    void open();
    return () => { live = false; window.clearTimeout(timer); off(); };
  }, [controller, threadId]);
  const { refresh } = shell;
  useEffect(() => { if (loadState === "ready") refresh(); }, [loadState, state.running, state.pending?.id, refresh]); // the sidebar shows the dot and the title

  const sent = list.length;
  useEffect(() => { if (sent > 0) toLatest(); }, [sent]); // eslint-disable-line react-hooks/exhaustive-deps -- a new message pins to the bottom once

  const p = state.pending;
  const blocked = state.running || p !== null;
  const send = (prompt: string) => void controller.send(prompt);
  const submit = (t: string) => { setText(""); send(t); };
  const fill = (prompt: string) => { setText(prompt); setFocusTick((n) => n + 1); };
  const openDoc = (d: DocCard) => viewer.open({ id: d.artifactId, version: d.version });
  const downloadDoc = (d: DocCard) => {
    setNotice(null);
    client.download(d.artifactId, d.version).then((text) => saveText(d.filename, text), () => setNotice("The document could not be downloaded. Try again."));
  };
  const openSource = (a: SourceAction, s: ReportSource) => (a.kind === "artifact" ? viewer.open({ id: a.id, version: a.version }) : openWhy({ title: `Source: ${s.label}`, ids: [s.id] }));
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
  const composer = (
    <Composer value={text} onChange={setText} onSend={submit} onStop={() => void controller.stop()} running={state.running} answering={state.answering} canSend={!blocked}
      placeholder={p !== null ? "Answer the question above first" : "Ask for research or a patent review"} autoFocus focusTick={focusTick} />
  );
  const empty = list.length === 0 && !state.running;
  if (loadState !== "ready") return <ChatNotice load={loadState} />;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className={`flex items-center justify-between px-4 py-2 ${shell.sidebarHidden ? "" : "lg:hidden"}`}>
        <div className="flex items-center gap-2">
          {shell.sidebarHidden && <button type="button" aria-label="Open chats" onClick={shell.openSidebar} className="flex size-8 items-center justify-center rounded-lg text-ink-2 hover:bg-hover hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"><Menu /></button>}
          <span className="text-sm font-medium text-ink-2 lg:hidden">Agent harness</span>
        </div>
        <button type="button" aria-expanded={details} onClick={() => setDetails(!details)} className={`${btnGhost} lg:hidden`}>{details ? "Back to chat" : "Show run details"}</button>
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[minmax(0,1fr)_400px]">
        <main className={`relative flex min-h-0 min-w-0 flex-col ${details ? "max-lg:hidden" : ""}`}>
          <div ref={scroller} tabIndex={0} aria-label="Conversation" className="min-h-0 flex-1 overflow-y-auto [overflow-anchor:none] focus:outline-none">
            <div className="mx-auto w-full max-w-[728px] px-4 pb-6 pt-6">
              {empty ? (
                <div className="flex min-h-[calc(100dvh-12rem)] flex-col justify-center gap-8">
                  <h1 className="text-center text-[28px] font-semibold leading-9 text-ink">What should we look into?</h1>
                  {composer}
                  {welcome && <CapabilitiesCard welcome data={welcome} disabled={blocked} onSend={send} />}
                </div>
              ) : (
                <ol aria-label="Messages" className="space-y-8">
                  {list.map((x, i) => (
                    <ExchangeView key={x.user?.id ?? i} x={x} state={state} last={i === list.length - 1} runId={state.runId} onOpen={openOutput} onRecheck={recheck} onPick={openWhy} onArtifact={viewer.open} nameOf={nameOf}
                      locked={blocked} onSend={send} onFill={fill} onSource={openSource} onOpenDoc={openDoc} onDownloadDoc={downloadDoc} stale={needsRecheck(inspector)} staleRefs={inspector.staleRefs} rechecked={rechecked}>
                      {i === owner ? card : null}
                    </ExchangeView>
                  ))}
                </ol>
              )}
              {!empty && owner < 0 && card}
              {state.error && <p role="alert" className="mt-4 rounded-xl bg-bad-soft px-3 py-2 text-sm text-bad">{state.error}</p>}
              {notice && <p role="alert" className="mt-4 rounded-xl bg-bad-soft px-3 py-2 text-sm text-bad">{notice}</p>}
            </div>
          </div>
          {!empty && (
            <div className="px-4 pb-4 pt-1">
              <div className="relative mx-auto w-full max-w-[728px]">
                <ScrollToLatest show={showLatest} onClick={toLatest} />
                {composer}
              </div>
            </div>
          )}
        </main>
        <TrackerView state={inspector} tab={tab} focusId={focusId} pick={pick} className={details ? "" : "max-lg:hidden"} running={recheckOff(state)} onTab={setTab} onClaim={openClaim} onRecheck={recheck} onArtifact={viewer.open} />
      </div>
      {viewer.state && <ArtifactViewer {...viewer.state} onClose={viewer.close} onOpen={viewer.open} />}
    </div>
  );
}

interface ExchangeProps {
  x: Exchange; state: ChatState; last: boolean; locked: boolean; stale: boolean; staleRefs: Readonly<Record<string, string>>; rechecked: boolean; runId: string | null; children?: ReactNode;
  onSend: (prompt: string) => void; onFill: (prompt: string) => void; onSource: (a: SourceAction, s: ReportSource) => void; onOpenDoc: (d: DocCard) => void; onDownloadDoc: (d: DocCard) => void; onOpen: (id: string | null) => void;
  onRecheck: () => void; onPick: (p: WhyPick) => void; onArtifact: (t: ArtifactTarget) => void; nameOf: (id: string, version: number) => string | null;
}

function ExchangeView({ x, state, last, locked, stale, staleRefs, rechecked, runId, children, onSend, onFill, onSource, onOpenDoc, onDownloadDoc, onOpen, onRecheck, onPick, onArtifact, nameOf }: ExchangeProps) {
  const running = state.running;
  const live = running && (x.turn === null ? last : x.turn.runId === runId);
  const cards = x.turn ? turnCards(x.turn.tracker) : [];
  const route = x.turn?.tracker.route ?? null;
  const report = x.turn?.report ?? null;
  const cites: Cites | null = report && report.citations.length > 0 ? { byNumber: citedFindings(report), onSource } : null;
  const urls = report ? sourceUrls(report) : NO_URLS;
  const answering = x.replies.some((m) => m.content !== "");
  const shownReplies = replacesReply(cards) ? [] : x.replies;
  const retry = last && !locked && x.user ? () => onSend(x.user?.content ?? "") : null;
  return (
    <li className={`space-y-4 ${last ? "min-h-[calc(100dvh-16rem)]" : ""}`}>
      {x.user && <UserMessage text={x.user.content} />}
      {(x.turn || live) && <RunTimeline tracker={x.turn?.tracker ?? emptyTracker} running={live} answering={answering} stopped={x.turn?.stopped ?? false} agentLine={route ? handledBy(route.agent, route.reason) : null} />}
      {x.turn?.competitors && <CompetitorTable data={x.turn.competitors} />}
      {x.turn?.recommendations && <RecommendationTable data={x.turn.recommendations} onPick={onPick} onArtifact={onArtifact} nameOf={nameOf} />}
      {shownReplies.map((m) => <AssistantMessage key={m.id} text={m.content} streamingNow={state.streamingId === m.id} cites={cites} urls={urls} onRetry={m === shownReplies[shownReplies.length - 1] ? retry : null} />)}
      {x.turn && !live && <DocumentCards docs={x.turn.documents} staleRefs={staleRefs} onOpen={onOpenDoc} onDownload={onDownloadDoc} />}
      {x.turn?.stopped && <p className="text-[13px] text-ink-3">Stopped. What was written stays; ask again any time.</p>}
      {report && <ReportCard report={report} showOverview={!answering && !live} onSource={onSource} />}
      {x.turn?.capabilities && <CapabilitiesCard data={x.turn.capabilities} disabled={locked} onSend={onSend} />}
      {x.turn && <OutputChips tracker={x.turn.tracker} onOpen={onOpen} onArtifact={onArtifact} />}
      <TurnCards cards={cards} running={locked} stale={stale} rechecked={rechecked} onRecheck={onRecheck} />
      {children}
      {last && !running && report && <FollowUps items={report.follow_ups} onPick={onFill} />}
    </li>
  );
}

/** Before the chat shows: a short wait, or the reason there is nothing to show. */
function ChatNotice({ load }: { load: "loading" | "missing" | "failed" | "ready" }) {
  const shell = useShell();
  if (load === "loading" || load === "ready") return <p role="status" className="p-6 text-sm text-ink-3">Loading chat</p>;
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center">
      {shell.sidebarHidden && <button type="button" onClick={shell.openSidebar} className={btnGhost}>Open chats</button>}
      <h1 className="text-xl font-semibold text-ink">{load === "missing" ? "Chat not found" : "This chat could not load"}</h1>
      <p className="max-w-sm text-sm text-ink-2">{load === "missing" ? "It may have been deleted, or it may belong to another account." : "Check your connection and reload the page."}</p>
    </div>
  );
}
