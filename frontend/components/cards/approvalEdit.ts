// The edit flow of the approval card as plain data: one submit at a time, and a note once the fresh request arrives.

export interface EditFlow { sending: boolean; editedFrom: string | null } // editedFrom: the approval id the person edited
export const idleFlow: EditFlow = { sending: false, editedFrom: null };

export const EDITED_NOTE = "Edited. This is a new request; the old one was cancelled.";

/** The flow after a submit, or null when one is already on its way (no double submit). */
export function beginEdit(f: EditFlow, approvalId: string): EditFlow | null {
  return f.sending ? null : { sending: true, editedFrom: approvalId };
}

export const endEdit = (f: EditFlow): EditFlow => ({ ...f, sending: false });

/** The note for the card of `approvalId`: shown once it is a different request from the one that was edited. */
export function editedNote(f: EditFlow, approvalId: string): string | null {
  return f.editedFrom !== null && f.editedFrom !== approvalId ? EDITED_NOTE : null;
}

/** Field labels read "Recipient", "Packet": the key with a capital. */
export const fieldLabel = (key: string): string => key.charAt(0).toUpperCase() + key.slice(1).replace(/_/g, " ");
