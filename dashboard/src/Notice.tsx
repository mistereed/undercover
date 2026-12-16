import type { ReactNode } from "react";

export function Alert({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <p className="alert" role="alert">
      {children}
    </p>
  );
}

// Sits over the foot of the page, so the page doesn't move when the backend comes
// and goes.
export function NotResponding() {
  return (
    <p className="alert offline" role="alert">
      <strong>The backend isn&apos;t responding.</strong> This page keeps
      trying. If it doesn&apos;t come back, ask IT to check the claims platform.
    </p>
  );
}

// Something that couldn't be loaded, with a way back to where it's listed.
export function NotFound({
  what,
  children,
}: Readonly<{ what: string; children: ReactNode }>) {
  return (
    <section className="panel">
      <Alert>
        <strong>{`Couldn't load ${what}.`}</strong>
      </Alert>
      <p className="notice">
        It may not exist, or the backend isn&apos;t responding. {children}
      </p>
    </section>
  );
}

export function Loading({ what }: Readonly<{ what: string }>) {
  return <p className="muted loading">Loading {what}…</p>;
}

export function Empty({ children }: Readonly<{ children: ReactNode }>) {
  return <p className="empty">{children}</p>;
}
