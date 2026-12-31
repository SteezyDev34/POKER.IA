"use client";

import Link from "next/link";
import { useState } from "react";
import {
  follow,
  messageOf,
  type ActionType,
  type Advice,
  type Simulation,
  type SimulationCoach,
} from "@/lib/api";
import { describeAction, describeMove, percent, STREET_NAMES } from "@/lib/format";
import { Exchanges, Unverified } from "./chat";
import { CoachProgress } from "./coach-progress";
import { useMoney } from "./money";
import { Notice } from "./notice";

type Option = Advice["proposal"]["options"][number];

const JUDGEMENTS: Record<Option["judgement"], { label: string; tone: string }> = {
  conseillée: { label: "✓ Conseillée", tone: "good" },
  possible: { label: "~ Possible", tone: "debatable" },
  "à éviter": { label: "✕ À éviter", tone: "mistake" },
};

interface Props {
  simulation: Simulation;
  state: SimulationCoach;
  ready?: boolean;
  busy: boolean;
  onPlay: (type: ActionType, total?: number) => void;
  onChanged: () => void;
}

export function AdvicePanel({ simulation, state, ready, busy, onPlay, onChanged }: Props) {
  const { amount } = useMoney();
  const [steps, setSteps] = useState<(string | null)[]>();
  /** Texte en cours d'écriture. */
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string>();
  const { turn, actions } = simulation;
  const running = steps !== undefined || state.running;
  const heroTurn = turn?.is_hero ?? false;
  const current = state.advices.find((advice) => advice.step === actions.length);
  const earlier = state.advices.filter((advice) => advice.step < actions.length);

  async function ask() {
    setSteps([]);
    setDraft("");
    setError(undefined);
    try {
      await follow(`/simulations/${simulation.id}/coach/stream`, {}, (event) => {
        if (event.type === "step") {
          setSteps((last) => [...(last ?? []), event.tool]);
          setDraft("");
        } else if (event.type === "draft") {
          setDraft(event.text);
        }
      });
    } catch (failure) {
      setError(messageOf(failure));
    }
    setSteps(undefined);
    onChanged();
  }

  return (
    <section className="card">
      <div className="panel-header">
        <h2>Le coach</h2>
        {current && !running && ready && (
          <button type="button" className="link" onClick={ask}>
            Redemander
          </button>
        )}
      </div>
      {ready === false && (
        <Notice tone="info">
          <p>
            Le coach n&apos;est pas connecté : voir les <Link href="/reglages">réglages</Link>.
          </p>
        </Notice>
      )}
      {!heroTurn && !running && (
        <p className="muted">
          {simulation.finished
            ? "La main est terminée. Annule la dernière action pour essayer autre chose."
            : "Valide les actions adverses jusqu'à ton tour : le coach pourra alors te conseiller."}
        </p>
      )}
      {heroTurn && !current && !running && ready && (
        <button type="button" className="primary" onClick={ask}>
          Quelles sont mes possibilités ?
        </button>
      )}
      {running && <CoachProgress steps={steps ?? []} draft={steps && draft} />}
      {error && <Notice tone="error">{error}</Notice>}
      {current && (
        <AdviceDetail
          simulation={simulation}
          advice={current}
          onPlay={busy ? undefined : onPlay}
        />
      )}
      {earlier.toReversed().map((advice) => {
        const played = actions[advice.step];
        const exchanges = state.exchanges.filter(({ step }) => step === advice.step);
        return (
          <details key={advice.run_id} className="earlier-advice">
            <summary>
              {STREET_NAMES[advice.street]} · tu as choisi : {describeAction(played, amount)}
            </summary>
            <AdviceDetail simulation={simulation} advice={advice} />
            {exchanges.length > 0 && (
              <div className="chat">
                <h4>Tes questions</h4>
                <Exchanges exchanges={exchanges} />
              </div>
            )}
          </details>
        );
      })}
    </section>
  );
}

interface DetailProps {
  simulation: Simulation;
  advice: Advice;
  /** Absent : le conseil porte sur un moment passé. */
  onPlay?: Props["onPlay"];
}

function AdviceDetail({ simulation, advice, onPlay }: DetailProps) {
  const { amount, text } = useMoney();
  const { proposal, equity, required_equity } = advice;
  const villain = simulation.players.find(
    (player) => player.player_id === proposal.villain?.player_id,
  );

  function choose({ move, total_bb }: Option) {
    const { min_total_bb: min, max_total_bb: max } = simulation.turn!;
    // Le coach peut arrondir un tapis : rester dans les limites.
    const total = total_bb === null ? undefined : Math.max(min, Math.min(max, total_bb));
    onPlay!(move, total);
  }

  return (
    <div className="advice">
      <p>{text(proposal.situation)}</p>
      <ol className="decisions">
        {proposal.options.map((option, index) => {
          const { label, tone } = JUDGEMENTS[option.judgement];
          return (
            <li key={index} className={`verdict-${tone}`}>
              <div className="option-title">
                <b>{describeMove(option.move, option.total_bb, amount)}</b>
                <span className={`badge ${tone}`}>{label}</span>
                {onPlay && (
                  <button type="button" onClick={() => choose(option)}>
                    Jouer
                  </button>
                )}
              </div>
              <p>{text(option.reason)}</p>
            </li>
          );
        })}
      </ol>
      {(equity !== null || required_equity !== null) && (
        <dl className="figures">
          {equity !== null && (
            <div>
              <dt>Ton equity</dt>
              <dd>{percent(equity)}</dd>
            </div>
          )}
          {required_equity !== null && (
            <div>
              <dt>Equity nécessaire</dt>
              <dd>{percent(required_equity)}</dd>
            </div>
          )}
        </dl>
      )}
      <h4>Et ensuite</h4>
      <p>{text(proposal.plan)}</p>
      {proposal.villain && (
        <>
          <h4>Range estimée de {villain?.pseudo ?? "l'adversaire"}</h4>
          <p>
            <code className="range">{proposal.villain.range}</code>
          </p>
          <p>{text(proposal.villain.reasoning)}</p>
        </>
      )}
      <h4>Selon son profil</h4>
      <p>{text(proposal.adjustment)}</p>
      <h4>
        Référence{" "}
        {proposal.source === "déduction" && <span className="badge neutral">Déduction</span>}
      </h4>
      <p>{text(proposal.reference)}</p>
      {advice.unverified_numbers.length > 0 && (
        <p className="warning small">
          ⚠ Chiffres non vérifiés dans le texte : {" "}
          <Unverified numbers={advice.unverified_numbers} />
        </p>
      )}
    </div>
  );
}
