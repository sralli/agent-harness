import { cellText, type TableData } from "./tables";

function DataTable({ title, data }: { title: string; data: TableData }) {
  return (
    <table aria-label={title}>
      <caption>{title}</caption>
      <thead><tr><th />{data.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
      <tbody>
        {data.rows.map((r) => (
          <tr key={r.key}>
            <th scope="row">{r.label}</th>
            {r.cells.map((c, i) => (
              <td key={i}>{cellText(c)}{c.state === "known" && c.sourceId ? ` [${c.sourceId}]` : ""}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export const RecommendationTable = ({ data }: { data: TableData }) => <DataTable title="Recommendations" data={data} />;
export const CompetitorTable = ({ data }: { data: TableData }) => <DataTable title="Competitors" data={data} />;
