"use client";
import { useId, useState, type FormEvent } from "react";
import type { ApprovalInterrupt } from "../../app/(chat)/lib/contract";
import { btnGhost, btnPrimary, input } from "../ui";
import { fieldLabel } from "./approvalEdit";

/** Render with `key={a.approvalId}`: a fresh approval starts the card again in Approve / Reject / Edit. */
export function ApprovalCard(props: {
  a: ApprovalInterrupt;
  document: string; // the document's name, from the saved outputs
  builtFrom: string[]; // names of the work the document was made from
  sending: boolean; // an edit is on its way: the submit is off
  note: string | null; // set once this card is the fresh request after an edit
  onApprove: () => void;
  onReject: () => void;
  onEdit: (recipient: string, args: Record<string, string>) => void;
}) {
  const { a } = props;
  const id = useId();
  const [editing, setEditing] = useState(false);
  const [recipient, setRecipient] = useState(a.recipient);
  const [args, setArgs] = useState(a.args);
  const submit = (e: FormEvent) => { e.preventDefault(); props.onEdit(recipient, args); };
  const shown = Object.entries(args).filter(([, v]) => editing || !v.startsWith(a.packetId));
  return (
    <section aria-label="Approval required" className="space-y-3 rounded-card border border-line-strong bg-canvas p-4">
      <h3 className="text-sm font-medium text-ink">Approve this action?</h3>
      {props.note && <p role="status" className="rounded-lg bg-surface px-3 py-1.5 text-sm text-ink">{props.note}</p>}
      <form onSubmit={submit} className="space-y-3">
        <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-1.5 text-sm">
          <dt className="text-ink-3">Action</dt><dd className="text-ink">Send {props.document} v{a.packetVersion} to {a.recipient}</dd>
          <dt className="text-ink-3">Tool</dt><dd className="font-mono text-[13px] text-ink-2">{a.tool}</dd>
          <dt className="text-ink-3">{editing ? <label htmlFor={`${id}-recipient`}>Recipient</label> : "Recipient"}</dt>
          <dd>{editing ? <input id={`${id}-recipient`} className={input} value={recipient} onChange={(e) => setRecipient(e.target.value)} /> : a.recipient}</dd>
          <dt className="text-ink-3">Document</dt><dd>{props.document} version {a.packetVersion}</dd>
          {props.builtFrom.length > 0 && <><dt className="text-ink-3">Built from</dt><dd>{props.builtFrom.join(", ")}</dd></>}
          {shown.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-ink-3">{editing ? <label htmlFor={`${id}-${k}`}>{fieldLabel(k)}</label> : k}</dt>
              <dd>{editing ? <input id={`${id}-${k}`} className={input} value={v} onChange={(e) => setArgs({ ...args, [k]: e.target.value })} /> : v}</dd>
            </div>
          ))}
        </dl>
        <div className="flex flex-wrap gap-2">
          {editing ? (
            <>
              <button type="submit" className={btnPrimary} disabled={props.sending}>{props.sending ? "Sending edit" : "Send edit for fresh approval"}</button>
              <button type="button" className={btnGhost} disabled={props.sending} onClick={() => setEditing(false)}>Cancel edit</button>
            </>
          ) : (
            <>
              <button type="button" className={btnPrimary} onClick={props.onApprove}>Approve</button>
              <button type="button" className={btnGhost} onClick={props.onReject}>Reject</button>
              <button type="button" className={btnGhost} onClick={() => setEditing(true)}>Edit</button>
            </>
          )}
        </div>
      </form>
    </section>
  );
}
