"use client";

import { useState } from "react";
import { messageOf, post, type Settings } from "@/lib/api";
import { Notice } from "./notice";

type Provider = Settings["coach_provider"];

const CHOICES: { value: Provider; name: string; help: string }[] = [
  {
    value: "claude_code",
    name: "Claude Code",
    help: "Avec ton abonnement Claude. Chaque demande compte dans ses limites.",
  },
  {
    value: "api",
    name: "API Claude",
    help: "Avec une clé API, facturée à l'usage, en plus de l'abonnement.",
  },
];

interface Props {
  settings: Settings;
  onSaved: () => void;
}

export function CoachForm({ settings, onSaved }: Props) {
  const [saved, setSaved] = useState(settings);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function choose(provider: Provider) {
    setBusy(true);
    setError(undefined);
    try {
      setSaved(await post<Settings>("/settings/coach", { provider }, "PUT"));
      onSaved();
    } catch (failure) {
      setError(messageOf(failure));
    }
    setBusy(false);
  }

  return (
    <fieldset className="choices" disabled={busy}>
      <legend>IA utilisée pour les réponses</legend>
      {CHOICES.map(({ value, name, help }) => (
        <label key={value}>
          <input
            type="radio"
            name="coach"
            checked={saved.coach_provider === value}
            onChange={() => choose(value)}
          />
          <span>
            <strong>{name}</strong>
            <span className="muted">{help}</span>
          </span>
        </label>
      ))}
      {error && <Notice tone="error">{error}</Notice>}
      {saved.coach_problem === null ? (
        <Notice tone="ok">Le coach peut répondre.</Notice>
      ) : (
        <Notice tone="error">{saved.coach_problem}</Notice>
      )}
    </fieldset>
  );
}
