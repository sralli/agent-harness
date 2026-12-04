import type { WhyPick } from "../tracker/why";
import { cellText, rowChips, type Cell, type SourceChip, type TableData } from "./tables";

interface Props { title: string; data: TableData; onPick?: (p: WhyPick) => void; detailFrom?: number }

function Chips({ chips, onPick }: { chips: SourceChip[]; onPick?: (p: WhyPick) => void }) {
  return (
    <ul className="flex flex-wrap gap-1">
      {chips.map((c) => (
        <li key={c.id}>
          <button type="button" title={`Show the excerpt for ${c.sourceId}`} onClick={() => onPick?.({ title: `Source ${c.sourceId}`, ids: [c.sourceId] })}
            className="rounded-full border border-slate-300 bg-slate-50 px-2 py-0.5 text-xs text-slate-800 hover:bg-slate-100">
            {c.research && <span className="mr-1 text-slate-500">research</span>}{c.label}
          </button>
        </li>
      ))}
    </ul>
  );
}

function CellView({ c, onPick }: { c: Cell; onPick?: (p: WhyPick) => void }) {
  if (c.state === "known" && c.chips) return <Chips chips={c.chips} onPick={onPick} />;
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
function DataTable({ title, data, onPick, detailFrom }: Props) {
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
                  {r.cells.slice(0, split).map((c, i) => <td key={i} className={`px-4 py-2 align-top ${tone(c)}`}><CellView c={c} onPick={onPick} /></td>)}
                </tr>
                {split < data.columns.length && (
                  <tr>
                    <td colSpan={split + 1} className="px-4 pb-3">
                      <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-3">
                        {r.cells.slice(split).map((c, i) => (
                          <div key={i} className="min-w-0">
                            <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">{data.columns[split + i]}</dt>
                            <dd className={tone(c)}><CellView c={c} onPick={onPick} /></dd>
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

export const RecommendationTable = ({ data, onPick }: { data: TableData; onPick?: (p: WhyPick) => void }) => <DataTable title="Recommendations" data={data} onPick={onPick} detailFrom={4} />;
export const ClaimChartTable = ({ data }: { data: TableData }) => <DataTable title="Claim chart" data={data} />;
export const CompetitorTable = ({ data }: { data: TableData }) => <DataTable title="Competitors" data={data} />;
