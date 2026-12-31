"use client";

import { useState, type FormEvent } from "react";
import type { ActionType, Simulation } from "@/lib/api";
import { percent } from "@/lib/format";
import { parseAmount } from "@/lib/simulation";
import { useMoney } from "./money";

interface Props {
  turn: NonNullable<Simulation["turn"]>;
  /** Null : c'est au héros. */
  name: string | null;
  busy: boolean;
  onPlay: (type: ActionType, total?: number) => void;
}

/** Actions permises pour le joueur dont c'est le tour. */
export function TurnPanel({ turn, name, busy, onPlay }: Props) {
  const money = useMoney();
  const [typed, setTyped] = useState("");
  const { aggression, min_total_bb: min, max_total_bb: max } = turn;
  const value = parseAmount(typed);
  const amount = value && money.toBb(value, min, max);
  const allowed = amount !== null && amount >= min && amount <= max;
  const verb = aggression === "bet" ? "Miser" : "Relancer à";

  function submit(event: FormEvent) {
    event.preventDefault();
    if (aggression && allowed && !busy) onPlay(aggression, amount);
  }

  return (
    <div className="turn-panel">
      <p className="turn-title">
        <b>{name ? `Que fait ${name} ?` : "À toi de jouer"}</b>
        {turn.required_equity !== null && !name && (
          <span className="muted"> Equity nécessaire pour payer : {percent(turn.required_equity)}</span>
        )}
      </p>
      <div className="turn-actions">
        {turn.can_check ? (
          <button type="button" onClick={() => onPlay("check")} disabled={busy}>
            Checker
          </button>
        ) : (
          <>
            <button type="button" onClick={() => onPlay("fold")} disabled={busy}>
              Se coucher
            </button>
            <button type="button" onClick={() => onPlay("call")} disabled={busy}>
              Payer {money.amount(turn.to_call_bb)}
            </button>
          </>
        )}
      </div>
      {aggression && (
        <form className="turn-actions" onSubmit={submit}>
          <span className="muted">{verb}</span>
          {turn.sizes.map(({ label, total_bb }) => (
            <button
              key={label}
              type="button"
              onClick={() => onPlay(aggression, total_bb)}
              disabled={busy}
            >
              {money.amount(total_bb)} <small className="muted">{label}</small>
            </button>
          ))}
          <label className="inline">
            Autre
            <input
              inputMode="decimal"
              size={6}
              value={typed}
              placeholder={money.symbol}
              onChange={(event) => setTyped(event.target.value)}
            />
          </label>
          <button type="submit" disabled={busy || !allowed}>
            Valider
          </button>
          {typed && !allowed && (
            <small className="warning">
              Entre {money.amount(min)} et {money.amount(max)}
            </small>
          )}
        </form>
      )}
    </div>
  );
}
