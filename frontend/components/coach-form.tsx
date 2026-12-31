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

type Speed = Settings["coach_speed"];

const SPEEDS: { value: Speed; name: string; help: string }[] = [
  {
    value: "fast",
    name: "Rapide",
    help: "Réponse courte, l'essentiel seulement. Les calculs et les vérifications sont les mêmes.",
  },
  {
    value: "deep",
    name: "Approfondi",
    help: "Le coach réfléchit plus et détaille davantage. Plus lent, et consomme plus.",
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

  async function choose(change: { provider: Provider } | { speed: Speed }) {
    setBusy(true);
    setError(undefined);
    try {
      setSaved(await post<Settings>("/settings/coach", change, "PUT"));
      onSaved();
    } catch (failure) {
      setError(messageOf(failure));
    }
    setBusy(false);
  }

  return (
    <>
      <fieldset className="choices" disabled={busy}>
        <legend>IA utilisée pour les réponses</legend>
        {CHOICES.map(({ value, name, help }) => (
          <label key={value}>
            <input
              type="radio"
              name="coach"
              checked={saved.coach_provider === value}
              onChange={() => choose({ provider: value })}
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
      <fieldset className="choices" disabled={busy}>
        <legend>Vitesse des réponses</legend>
        {SPEEDS.map(({ value, name, help }) => (
          <label key={value}>
            <input
              type="radio"
              name="speed"
              checked={saved.coach_speed === value}
              onChange={() => choose({ speed: value })}
            />
            <span>
              <strong>{name}</strong>
              <span className="muted">{help}</span>
            </span>
          </label>
        ))}
      </fieldset>
    </>
  );
}
