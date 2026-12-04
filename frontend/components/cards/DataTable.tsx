import { cellText, type TableData } from "./tables";

function DataTable({ title, data }: { title: string; data: TableData }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
      <div className="overflow-x-auto">
        <table aria-label={title} className="w-full border-collapse text-left text-sm">
          <caption className="px-4 pt-3 pb-2 text-left text-sm font-semibold text-slate-900">{title}</caption>
          <thead>
            <tr className="border-y border-slate-200 bg-slate-50 text-xs uppercase tracking-wide text-slate-600">
              <th className="px-4 py-2" />
              {data.columns.map((c) => <th key={c} className="px-4 py-2 font-medium">{c}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {data.rows.map((r) => (
              <tr key={r.key}>
                <th scope="row" className="whitespace-nowrap px-4 py-2 font-medium text-slate-900">{r.label}</th>
                {r.cells.map((c, i) => (
                  <td key={i} className={`px-4 py-2 ${c.state === "known" ? "text-slate-800" : "italic text-slate-500"}`}>
                    {cellText(c)}
                    {c.state === "known" && c.sourceId ? <span className="ml-1 text-xs text-slate-500">[{c.sourceId}]</span> : null}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export const RecommendationTable = ({ data }: { data: TableData }) => <DataTable title="Recommendations" data={data} />;
export const ClaimChartTable = ({ data }: { data: TableData }) => <DataTable title="Claim chart" data={data} />;
export const CompetitorTable = ({ data }: { data: TableData }) => <DataTable title="Competitors" data={data} />;
