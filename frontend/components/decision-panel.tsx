"use client";

import Link from "next/link";
import { useState } from "react";
import {
  follow,
  messageOf,
  type CoachState,
  type Decision,
  type Hand,
  type ReviewedDecision,
} from "@/lib/api";
import { bb, describeMove, formatDate, percent, points, STREET_NAMES, VERDICTS } from "@/lib/format";
import { CoachProgress } from "./coach-progress";
import { Notice } from "./notice";

interface Props {
  hand: Hand;
  state: CoachState;
  ready?: boolean;
  /** Décision affichée dans le replayer, à partir de 0. -1 : aucune. */
  current: number;
  onSelect: (decision: number) => void;
  onChanged: () => void;
}

export function DecisionPanel({ hand, state, ready, current, onSelect, onChanged }: Props) {
  const [steps, setSteps] = useState<(string | null)[]>();
  /** Texte en cours d'écriture. */
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string>();
  const { analysis, decisions } = state;
  const running = steps !== undefined || state.analysis_running;

  async function analyse(refresh: boolean) {
    setSteps([]);
    setDraft("");
    setError(undefined);
    try {
      await follow(`/hands/${hand.id}/analysis/stream`, { refresh }, (event) => {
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
        <h2>Tes décisions</h2>
        {analysis && !running && ready && (
          <button type="button" className="link" onClick={() => analyse(true)}>
            Refaire l&apos;analyse
          </button>
        )}
      </div>

      {decisions.length === 0 && (
        <p className="empty">Rien à revoir ici : aucune décision, ou un fold préflop évident.</p>
      )}
      {analysis && <p className="summary">{analysis.summary}</p>}
      {decisions.length > 0 && !analysis && !running && ready && (
        <button type="button" className="primary" onClick={() => analyse(false)}>
          Demander l&apos;analyse au coach
        </button>
      )}
      {decisions.length > 0 && !analysis && ready === false && (
        <Notice tone="info">
          <p>
            Le coach n&apos;est pas connecté : voir les <Link href="/reglages">réglages</Link>.
          </p>
        </Notice>
      )}
      {running && <CoachProgress steps={steps ?? []} draft={steps && draft} />}
      {error && <Notice tone="error">{error}</Notice>}

      <ol className="decisions">
        {decisions.map(({ decision, required_equity }, index) => (
          <DecisionItem
            key={decision.number}
            hand={hand}
            decision={decision}
            requiredEquity={required_equity}
            reviewed={analysis?.decisions.find((item) => item.decision.number === decision.number)}
            open={index === current}
            onSelect={() => onSelect(index)}
          />
        ))}
      </ol>

      {analysis && (
        <div className="muted small">
          {analysis.missing.length > 0 && <p>Ce qui manquait : {analysis.missing.join(" ; ")}</p>}
          {analysis.unverified_numbers.length > 0 && (
            <p className="warning">
              ⚠ Chiffres non vérifiés dans le texte : {analysis.unverified_numbers.join(" ; ")}
            </p>
          )}
          <p>
            Analyse du {formatDate(analysis.created_at)}, faite sans connaître ni les cartes adverses
            ni la fin du coup.
          </p>
        </div>
      )}
    </section>
  );
}

interface ItemProps {
  hand: Hand;
  decision: Decision;
  requiredEquity: number | null;
  reviewed?: ReviewedDecision;
  open: boolean;
  onSelect: () => void;
}

function DecisionItem({ hand, decision, requiredEquity, reviewed, open, onSelect }: ItemProps) {
  const review = reviewed?.review;
  const verdict = review && VERDICTS[review.verdict];
  const villain = hand.players.find((player) => player.player_id === review?.villain?.player_id);
  const sized = decision.played === "bet" || decision.played === "raise";
  const played = describeMove(decision.played, sized ? decision.played_total_bb : null);
  const advised = review && describeMove(review.recommended, review.recommended_total_bb);
  const same = review?.recommended === decision.played;
  return (
    <li className={verdict && `verdict-${verdict.tone}`}>
      <button type="button" className="decision-title" aria-expanded={open} onClick={onSelect}>
        <span>
          <b>{STREET_NAMES[decision.street]}</b> · {played}
        </span>
        {verdict && (
          <span className={`badge ${verdict.tone}`}>
            {verdict.mark} {verdict.label}
          </span>
        )}
      </button>
      {open && (
        <div className="decision-body">
          <dl className="figures">
            <div>
              <dt>Pot</dt>
              <dd>{bb(decision.pot_before_bb)}</dd>
            </div>
            <div>
              <dt>À payer</dt>
              <dd>{bb(decision.to_call_bb)}</dd>
            </div>
            {requiredEquity !== null && (
              <div>
                <dt>Equity nécessaire</dt>
                <dd>{percent(requiredEquity)}</dd>
              </div>
            )}
            {reviewed && reviewed.equity !== null && (
              <div>
                <dt>Ton equity</dt>
                <dd>{percent(reviewed.equity)}</dd>
              </div>
            )}
            {reviewed && reviewed.equity_gap !== null && (
              <div>
                <dt>Écart</dt>
                <dd className={reviewed.equity_gap < 0 ? "lost" : "won"}>
                  {points(reviewed.equity_gap)}
                </dd>
              </div>
            )}
          </dl>
          {review && (
            <>
              <p className="comparison">
                <span>
                  Joué : <b>{played}</b>
                </span>
                <span>
                  Conseillé : <b>{advised}</b>
                  {same && advised === played && " (pareil)"}
                </span>
              </p>
              <p>{review.explanation}</p>
              {review.villain && (
                <>
                  <h4>Range estimée de {villain?.pseudo ?? "l'adversaire"}</h4>
                  <p>
                    <code className="range">{review.villain.range}</code>
                  </p>
                  <p>{review.villain.reasoning}</p>
                </>
              )}
              <h4>Selon son profil</h4>
              <p>{review.adjustment}</p>
              <h4>
                Référence{" "}
                {review.source === "déduction" && <span className="badge neutral">Déduction</span>}
              </h4>
              <p>{review.reference}</p>
            </>
          )}
        </div>
      )}
    </li>
  );
}
