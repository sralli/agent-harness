import { Fragment } from "react";
import { splitIds } from "./recordIds";

/** Text with each record id kept on one line. */
export function Ids({ text }: { text: string }) {
  return <>{splitIds(text).map((r, i) => (r.id ? <span key={i} className="whitespace-nowrap">{r.text}</span> : <Fragment key={i}>{r.text}</Fragment>))}</>;
}
