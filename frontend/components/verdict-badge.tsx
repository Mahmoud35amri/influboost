import clsx from "clsx";

type Band = "high" | "medium" | "low" | "unknown";

export function VerdictBadge({
  label,
  band,
}: {
  label: string;
  band: Band;
}) {
  return (
    <span className={clsx("pill", `verdict-${band === "medium" ? "mid" : band}`)}>
      <span className={clsx("pill-dot", band)} />
      {label.replace(/_/g, " ")}
    </span>
  );
}
