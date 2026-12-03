"use client";
import { useState } from "react";
import type { ApprovalInterrupt } from "../../app/(chat)/lib/contract";

export function ApprovalCard(props: {
  a: ApprovalInterrupt;
  onApprove: () => void;
  onReject: () => void;
  onEdit: (recipient: string, args: Record<string, string>) => void;
}) {
  const { a } = props;
  const [editing, setEditing] = useState(false);
  const [recipient, setRecipient] = useState(a.recipient);
  const [args, setArgs] = useState(a.args);
  return (
    <section aria-label="Approval required">
      <h3>Approve this action?</h3>
      <dl>
        <dt>Tool</dt><dd>{a.tool}</dd>
        <dt>Recipient</dt>
        <dd>{editing ? <input value={recipient} onChange={(e) => setRecipient(e.target.value)} /> : a.recipient}</dd>
        <dt>Packet</dt><dd>{a.packetId} version {a.packetVersion}</dd>
        {Object.entries(args).map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{editing ? <input value={v} onChange={(e) => setArgs({ ...args, [k]: e.target.value })} /> : v}</dd>
          </div>
        ))}
      </dl>
      {editing ? (
        <>
          <button onClick={() => props.onEdit(recipient, args)}>Send edit for fresh approval</button>
          <button onClick={() => setEditing(false)}>Cancel edit</button>
        </>
      ) : (
        <>
          <button onClick={props.onApprove}>Approve</button>
          <button onClick={props.onReject}>Reject</button>
          <button onClick={() => setEditing(true)}>Edit</button>
        </>
      )}
    </section>
  );
}
