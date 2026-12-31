import { TOOL_STEPS } from "@/lib/format";
import { useMoney } from "./money";

/** Étapes déjà faites par le coach, regroupées, puis celle en cours. */
export function CoachProgress({ steps, draft }: { steps: (string | null)[]; draft?: string }) {
  const money = useMoney();
  const done = new Map<string, number>();
  for (const tool of steps) {
    if (tool) done.set(tool, (done.get(tool) ?? 0) + 1);
  }
  if (draft) {
    return (
      <div className="draft">
        <p>{money.text(draft)}</p>
        <p className="muted small" role="status">
          Le coach écrit… Ses chiffres seront vérifiés à la fin.
        </p>
      </div>
    );
  }
  return (
    <div className="progress" role="status">
      <span className="spinner" aria-hidden />
      <div>
        {steps.at(-1) == null ? "Le coach réfléchit…" : `${TOOL_STEPS[steps.at(-1)!] ?? "Travaille"}…`}
        {done.size > 0 && (
          <ul>
            {[...done].map(([tool, times]) => (
              <li key={tool}>
                {TOOL_STEPS[tool] ?? tool}
                {times > 1 && ` × ${times}`}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
