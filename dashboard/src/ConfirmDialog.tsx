import { useEffect, useId, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Button } from "./Button";
import { reasonFor } from "./format";
import { Alert } from "./Notice";

// The dashboard's own confirmation. It closes once the action is done, and stays open
// with the reason when the action is refused.
export function ConfirmDialog({
  title,
  confirm,
  danger = false,
  ready = true,
  onConfirm,
  onClose,
  children,
}: Readonly<{
  title: string;
  confirm: string;
  danger?: boolean;
  ready?: boolean;
  onConfirm: () => Promise<unknown>;
  onClose: () => void;
  children: ReactNode;
}>) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  const act = () => {
    setSending(true);
    setError("");
    onConfirm()
      .then(onClose)
      .catch((e: unknown) => {
        setError(reasonFor(e, "That didn't work. Try again."));
        setSending(false);
      });
  };

  return (
    <dialog ref={dialog} aria-labelledby={titleId} onClose={onClose}>
      <h2 id={titleId}>{title}</h2>
      {children}
      {error && <Alert>{error}</Alert>}
      <div className="dialog-actions">
        <Button kind="quiet" disabled={sending} onClick={onClose}>
          Cancel
        </Button>
        <Button
          kind={danger ? "danger" : "primary"}
          disabled={sending || !ready}
          onClick={act}
        >
          {confirm}
        </Button>
      </div>
    </dialog>
  );
}
