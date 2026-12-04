import type { WhyPick } from "../tracker/why";
import type { ArtifactTarget } from "../artifacts/open";
import { cellText, chipView, rowChips, type Cell, type SourceChip, type TableData } from "./tables";

/** What a chip can do: open the Why panel, or open an artifact (research chips) with its name. */
interface Actions { onPick?: (p: WhyPick) => void; onArtifact?: (t: ArtifactTarget) => void; nameOf?: (id: string, version: number) => string | null }
interface Props extends Actions { title: string; data: TableData; detailFrom?: number }

function Chips({ chips, onPick, onArtifact, nameOf }: { chips: SourceChip[] } & Actions) {
  return (
    <ul className="flex flex-wrap gap-1">
      {chips.map((c) => {
        const v = chipView(c, nameOf);
        const open = v.action.kind === "artifact" && onArtifact !== undefined;
        return (
          <li key={c.id}>
            <button type="button" title={open ? `Open ${v.label}` : `Show the excerpt for ${c.sourceId}`}
              onClick={() => {
                const a = v.action;
                if (a.kind === "artifact" && onArtifact) onArtifact({ id: a.id, version: a.version });
                else onPick?.({ title: `Source ${c.sourceId}`, ids: [c.sourceId] });
              }}
              className="rounded-full border border-slate-300 bg-slate-50 px-2 py-0.5 text-xs text-slate-800 hover:bg-slate-100">
              {c.research && <span className="mr-1 text-slate-500">research</span>}{v.label}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function CellView({ c, ...actions }: { c: Cell } & Actions) {
  if (c.state === "known" && c.chips) return <Chips chips={c.chips} {...actions} />;
  if (c.state === "known" && c.items) return <ul className="list-disc space-y-0.5 pl-4">{c.items.map((t) => <li key={t}>{t}</li>)}</ul>;
  return (
    <>
      {cellText(c)}
      {c.state === "known" && c.sourceId ? <span className="ml-1 text-xs text-slate-500">[{c.sourceId}]</span> : null}
    </>
  );
}

const tone = (c: Cell) => (c.state === "known" ? "text-slate-800" : "italic text-slate-500");

/** Columns from `detailFrom` on go in a details row under each candidate, so the table stays readable in a narrow pane. */
function DataTable({ title, data, detailFrom, ...actions }: Props) {
  const { onPick } = actions;
  const split = detailFrom ?? data.columns.length;
  return (
    <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
      <div className="overflow-x-auto">
        <table aria-label={title} className="w-full border-collapse text-left text-sm">
          <caption className="px-4 pt-3 pb-2 text-left text-sm font-semibold text-slate-900">{title}</caption>
          <thead>
            <tr className="border-y border-slate-200 bg-slate-50 text-xs uppercase tracking-wide text-slate-600">
              <th className="px-4 py-2" />
              {data.columns.slice(0, split).map((c) => <th key={c} className="px-4 py-2 font-medium">{c}</th>)}
            </tr>
          </thead>
          {data.rows.map((r) => {
            const chips = rowChips(r);
            return (
              <tbody key={r.key} className="border-b border-slate-100 last:border-b-0">
                <tr>
                  <th scope="row" className="whitespace-nowrap px-4 py-2 align-top font-medium text-slate-900">
                    {onPick && chips.length > 0
                      ? <button type="button" className="underline decoration-slate-300 hover:decoration-slate-700" onClick={() => onPick({ title: `Recommendation ${r.label}`, ids: chips.map((c) => c.sourceId) })}>{r.label}</button>
                      : r.label}
                  </th>
                  {r.cells.slice(0, split).map((c, i) => <td key={i} className={`px-4 py-2 align-top ${tone(c)}`}><CellView c={c} {...actions} /></td>)}
                </tr>
                {split < data.columns.length && (
                  <tr>
                    <td colSpan={split + 1} className="px-4 pb-3">
                      <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-3">
                        {r.cells.slice(split).map((c, i) => (
                          <div key={i} className="min-w-0">
                            <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">{data.columns[split + i]}</dt>
                            <dd className={tone(c)}><CellView c={c} {...actions} /></dd>
                          </div>
                        ))}
                      </dl>
                    </td>
                  </tr>
                )}
              </tbody>
            );
          })}
        </table>
      </div>
    </section>
  );
}

export const RecommendationTable = ({ data, ...actions }: { data: TableData } & Actions) => <DataTable title="Recommendations" data={data} detailFrom={4} {...actions} />;
export const ClaimChartTable = ({ data }: { data: TableData }) => <DataTable title="Claim chart" data={data} />;
export const CompetitorTable = ({ data }: { data: TableData }) => <DataTable title="Competitors" data={data} />;
