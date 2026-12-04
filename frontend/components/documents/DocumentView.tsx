"use client";
import { useMemo } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { Children, type ReactNode } from "react";
import { Ids } from "../Ids";
import { documentTarget, linkMarkers, sourceTarget, splitDocument } from "./model";

function jump(n: number) {
  const el = document.getElementById(`source-${n}`);
  el?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" });
  el?.focus({ preventScroll: true });
}

/** Text children of a table cell, with each record id kept whole. */
const ids = (children: ReactNode) => Children.map(children, (c) => (typeof c === "string" ? <Ids text={c} /> : c));

function components(onOpenDocument: ((id: string, version: number) => void) | undefined): Components {
  return {
  a: ({ children, href }) => {
    const doc = documentTarget(href);
    if (doc !== null) {
      if (onOpenDocument === undefined) return <>{children}</>;
      return <a href={href} onClick={(e) => { e.preventDefault(); onOpenDocument(doc.id, doc.version); }} className="underline underline-offset-2">{children}</a>;
    }
    const n = sourceTarget(href);
    if (n === null) return <>{children}</>; // a document holds no outside links: URLs are shown as text in the source list
    return <a href={href} onClick={(e) => { e.preventDefault(); jump(n); }} className="mx-0.5 inline-flex h-[18px] min-w-[18px] translate-y-[-1px] items-center justify-center rounded-full bg-pressed px-1 align-middle text-[11px] font-medium tabular-nums leading-none text-ink-2 no-underline hover:bg-line-strong">{n}</a>;
  },
  img: () => null,
  td: ({ children }) => <td>{ids(children)}</td>,
  th: ({ children }) => <th>{ids(children)}</th>,
  table: ({ children }) => <div className="table-wrap"><table>{children}</table></div>,
  };
}

/** A saved document as a readable page: headings, tables and quotes, with each [n] marker linked to its entry in the numbered source list. */
export function DocumentView({ markdown, onOpenDocument }: { markdown: string; onOpenDocument?: (id: string, version: number) => void }) {
  const doc = useMemo(() => splitDocument(markdown), [markdown]);
  const known = useMemo(() => new Set(doc.sources.map((s) => s.n)), [doc]);
  const body = useMemo(() => linkMarkers(doc.body, known), [doc, known]);
  const parts = useMemo(() => components(onOpenDocument), [onOpenDocument]);
  const md = (text: string) => <ReactMarkdown remarkPlugins={[remarkGfm]} components={parts} disallowedElements={["img"]}>{text}</ReactMarkdown>;
  return (
    <article aria-label="Document" className="prose-chat prose-doc">
      {md(body)}
      {doc.sources.length > 0 && (
        <section aria-label="Sources">
          <h2>Sources</h2>
          <ol className="source-list">
            {doc.sources.map((s) => <li key={s.n} id={`source-${s.n}`} tabIndex={-1} value={s.n} className="focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">{s.text}</li>)}
          </ol>
        </section>
      )}
      {doc.tail && md(doc.tail)}
    </article>
  );
}
