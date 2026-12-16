import type { ButtonHTMLAttributes } from "react";

type Kind = "primary" | "quiet" | "danger";

// The dashboard's buttons: primary for the main action, danger for one that stops or
// rejects something, and quiet for the rest.
export function Button({
  kind = "primary",
  type = "button",
  ...rest
}: Readonly<{ kind?: Kind } & ButtonHTMLAttributes<HTMLButtonElement>>) {
  return <button type={type} className={`button ${kind}`} {...rest} />;
}
