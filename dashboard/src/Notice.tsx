import type { ReactNode } from "react";

export function Alert({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <p className="alert" role="alert">
      {children}
    </p>
  );
}

export function NotResponding() {
  return (
    <Alert>
      The backend isn&apos;t responding. This page keeps trying; if it
      doesn&apos;t come back, ask IT to check the claims platform.
    </Alert>
  );
}

export function Loading({ what }: Readonly<{ what: string }>) {
  return <p className="muted">Loading {what}…</p>;
}

export function Empty({ children }: Readonly<{ children: ReactNode }>) {
  return <p className="empty">{children}</p>;
}
