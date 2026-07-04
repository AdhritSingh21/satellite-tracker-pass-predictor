import type { ReactNode } from "react";

export default function StatusBanner({
  kind,
  children,
}: {
  kind: "error" | "warn";
  children: ReactNode;
}) {
  return (
    <div className={`banner banner-${kind}`} role={kind === "error" ? "alert" : "status"}>
      {children}
    </div>
  );
}
