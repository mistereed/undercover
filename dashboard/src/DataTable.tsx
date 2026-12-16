import type { ReactNode } from "react";

export interface Column<Row> {
  head: string;
  number?: boolean;
  width?: string;
  nowrap?: boolean;
  cell: (row: Row) => ReactNode;
}

function cellClass<Row>({ number, nowrap }: Column<Row>) {
  if (number) return "number";
  return nowrap ? "nowrap" : undefined;
}

// A table with its numbers right-aligned under their heads. With widths, its columns
// keep their places as its rows change.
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
  const fixed = columns.some((column) => column.width);
  return (
    <div className="table-scroll">
      <table aria-label={label} className={fixed ? "fixed" : undefined}>
        <thead>
          <tr>
            {columns.map((column) => (
              <th
                key={column.head}
                className={cellClass(column)}
                style={{ width: column.width }}
              >
                {column.head}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)} className={rowClass(row)}>
              {columns.map((column) => (
                <td key={column.head} className={cellClass(column)}>
                  {column.cell(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
