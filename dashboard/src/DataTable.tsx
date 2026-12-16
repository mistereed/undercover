import type { ReactNode } from "react";

export interface Column<Row> {
  head: string;
  number?: boolean;
  cell: (row: Row) => ReactNode;
}

// A table with its numbers right-aligned under their heads.
export function DataTable<Row>({
  label,
  columns,
  rows,
  rowKey,
  rowClass = () => "",
}: Readonly<{
  label: string;
  columns: Column<Row>[];
  rows: Row[];
  rowKey: (row: Row) => string | number;
  rowClass?: (row: Row) => string;
}>) {
  return (
    <div className="table-scroll">
      <table aria-label={label}>
        <thead>
          <tr>
            {columns.map(({ head, number }) => (
              <th key={head} className={number ? "number" : undefined}>
                {head}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)} className={rowClass(row)}>
              {columns.map(({ head, number, cell }) => (
                <td key={head} className={number ? "number" : undefined}>
                  {cell(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
