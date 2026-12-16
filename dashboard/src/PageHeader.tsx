import type { ReactNode } from "react";

export function PageHeader({
  title,
  children,
  status,
}: Readonly<{ title: ReactNode; children: ReactNode; status?: ReactNode }>) {
  return (
    <header className="page-header">
      <div className="page-title">
        <h2>{title}</h2>
        {status}
      </div>
      <p>{children}</p>
    </header>
  );
}
