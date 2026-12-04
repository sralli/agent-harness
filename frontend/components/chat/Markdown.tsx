"use client";
import { Children, Fragment, createContext, useContext, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { repairMarkdown } from "../../app/(chat)/lib/markdownRepair";
import { splitCitations, type CitedFinding, type ReportSource, type SourceAction } from "../report/model";
import { Ids } from "../Ids";
import { CitationChip } from "./CitationChip";
import { allowedHref } from "./links";

export interface Cites { byNumber: ReadonlyMap<number, CitedFinding>; onSource: (a: SourceAction, s: ReportSource) => void }

/** Text with [n] markers drawn as citation badges; new words fade in while `fade` is set (keys keep earlier words from replaying). */
function Words({ text, cites, fade }: { text: string; cites: Cites | null; fade: boolean }) {
  const runs = cites === null ? [{ text }] : splitCitations(text, new Set(cites.byNumber.keys()));
  return (
    <>
      {runs.map((run, i) => {
        if ("cite" in run) {
          const cite = cites?.byNumber.get(run.cite);
          return cite && cites ? <CitationChip key={`c${i}`} cite={cite} onSource={cites.onSource} /> : null;
        }
        if (!fade) return <Ids key={`t${i}`} text={run.text} />;
        return (
          <Fragment key={`t${i}`}>
            {run.text.split(/(\s+)/).map((w, j) => (w === "" || /^\s+$/.test(w) ? w : <span key={j} className="word-in whitespace-nowrap"><Ids text={w} /></span>))}
          </Fragment>
        );
      })}
    </>
  );
}

const NO_URLS: ReadonlySet<string> = new Set();
const Ctx = createContext<{ cites: Cites | null; fade: boolean; urls: ReadonlySet<string> }>({ cites: null, fade: false, urls: NO_URLS });

/** A link only when its address is one of the stored sources' URLs; otherwise the words show without it. */
function SafeLink({ children, href }: { children?: ReactNode; href?: string }) {
  const { urls } = useContext(Ctx);
  const safe = allowedHref(href, urls);
  return safe === null ? <>{children}</> : <a href={safe} target="_blank" rel="noopener noreferrer nofollow">{children}</a>;
}

/** Wraps a block element so its text runs get citation badges and the word fade. Defined once: a new component type per render would remount every word. */
function wrap(Tag: string) {
  const Wrapped = ({ children, node: _node, ...rest }: { children?: ReactNode; node?: unknown }) => {
    void _node;
    const { cites, fade } = useContext(Ctx);
    const Element = Tag as unknown as React.ElementType;
    return <Element {...rest}>{Children.map(children, (child) => (typeof child === "string" ? <Words text={child} cites={cites} fade={fade} /> : child))}</Element>;
  };
  return Wrapped;
}

const COMPONENTS: Components = {
  p: wrap("p"), li: wrap("li"), td: wrap("td"), th: wrap("th"), strong: wrap("strong"), em: wrap("em"),
  h1: wrap("h1"), h2: wrap("h2"), h3: wrap("h3"), h4: wrap("h4"), blockquote: wrap("blockquote"),
  a: SafeLink,
  img: () => null, // model text never loads a picture
  table: ({ children }) => <div className="table-wrap"><table>{children}</table></div>,
};

/** Assistant prose. Half-written syntax is closed before parsing, so a cut-off bold, code span or table row never shows raw. */
export function Markdown({ text, streaming, cites, urls = NO_URLS }: { text: string; streaming: boolean; cites: Cites | null; urls?: ReadonlySet<string> }) {
  return (
    <div className="prose-chat">
      <Ctx.Provider value={{ cites, fade: streaming, urls }}>
        <ReactMarkdown remarkPlugins={[remarkGfm]} components={COMPONENTS} disallowedElements={["img"]}>{streaming ? repairMarkdown(text) : text}</ReactMarkdown>
      </Ctx.Provider>
    </div>
  );
}
