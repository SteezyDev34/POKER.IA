"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import type { CoachState, Hand, Settings, TablePlayer } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { buildReplay } from "@/lib/replay";
import { useApi } from "@/lib/use-api";
import { ActionLog } from "./action-log";
import { Chat } from "./chat";
import { DecisionPanel } from "./decision-panel";
import { Result } from "./home";
import { Notice } from "./notice";
import { PlayerPanel } from "./player-panel";
import { PokerTable } from "./poker-table";
import { StartSimulation } from "./start-simulation";

const POLL_MS = 3000;

export function HandReview({ handId }: { handId: string }) {
  const { data: hand, error } = useApi<Hand>(`/hands/${handId}`);
  if (error && !hand) {
    return (
      <Notice tone="error">
        {error} <Link href="/">Revenir à mes mains</Link>
      </Notice>
    );
  }
  return hand ? <Review hand={hand} /> : null;
}

function Review({ hand }: { hand: Hand }) {
  const replay = useMemo(() => buildReplay(hand), [hand]);
  const last = replay.frames.length - 1;
  const [index, setIndex] = useState(0);
  const [chosenId, setChosenId] = useState<number>();
  const [allHands, setAllHands] = useState(false);

  const settings = useApi<Settings>("/settings");
  const coach = useApi<CoachState>(`/hands/${hand.id}/coach`);
  const players = useApi<TablePlayer[]>(`/hands/${hand.id}/players?all_hands=${allHands}`);

  // Une demande lancée avant un rechargement de la page continue : attendre son résultat.
  const { reload } = coach;
  const waiting = coach.data?.analysis_running || coach.data?.pending_question != null;
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(reload, POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, reload]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const typing = (event.target as HTMLElement).closest("input, textarea, select");
      if (typing || event.altKey || event.ctrlKey || event.metaKey) return;
      if (event.key === "ArrowLeft") setIndex((current) => Math.max(0, current - 1));
      else if (event.key === "ArrowRight") setIndex((current) => Math.min(last, current + 1));
      else return;
      event.preventDefault();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [last]);

  // La décision en cours reste ouverte juste après avoir été jouée, pour voir l'effet.
  const decision = replay.decisionFrames.findLastIndex(
    (frame) => index === frame || index === frame + 1,
  );
  const selectedId = chosenId ?? mainRival(hand);
  const hero = hand.players.find((player) => player.is_hero);

  return (
    <div className="stack">
      <div className="review-header">
        <Link href="/">← Mes mains</Link>
        <h1>
          {hand.table_name} <span className="muted">{hand.stakes}</span>
        </h1>
        <span className="muted">{formatDate(hand.date)}</span>
        {hero && <Result value={hero.result_bb} />}
        {hand.session_id !== null && (
          <Link href={`/?session_id=${hand.session_id}`}>Mains de la session</Link>
        )}
      </div>
      <div className="review">
        <div className="stack">
          <section className="card">
            <PokerTable
              hand={hand}
              frame={replay.frames[index]}
              selectedId={selectedId}
              onSelect={setChosenId}
            />
            <div className="replay-controls">
              <button type="button" onClick={() => setIndex(0)} disabled={index === 0}>
                Début
              </button>
              <button type="button" onClick={() => setIndex(index - 1)} disabled={index === 0}>
                ← Précédent
              </button>
              <button
                type="button"
                className="primary"
                onClick={() => setIndex(index + 1)}
                disabled={index === last}
              >
                Suivant →
              </button>
              <button type="button" onClick={() => setIndex(last)} disabled={index === last}>
                Fin
              </button>
            </div>
            {hero && (
              <StartSimulation
                handId={hand.id}
                // Actions déjà faites au moment affiché.
                played={replay.actionFrames.filter((frame) => frame <= index).length}
                finished={replay.frames[index].toAct === null}
              />
            )}
            <ActionLog hand={hand} replay={replay} index={index} onSelect={setIndex} />
          </section>
          <PlayerPanel
            hand={hand}
            players={players.data}
            error={players.error}
            selectedId={selectedId}
            onSelect={setChosenId}
            allHands={allHands}
            onAllHands={setAllHands}
          />
        </div>
        <div className="stack">
          {coach.error && <Notice tone="error">{coach.error}</Notice>}
          {coach.data && (
            <>
              <DecisionPanel
                hand={hand}
                state={coach.data}
                ready={settings.data?.coach_ready}
                current={decision}
                onSelect={(number) => setIndex(replay.decisionFrames[number])}
                onChanged={reload}
              />
              <Chat
                path="/coach/questions/stream"
                body={{ hand_id: hand.id }}
                exchanges={coach.data.exchanges}
                pendingQuestion={coach.data.pending_question}
                label="Ta question sur cette main"
                placeholder="Et s'il bluffe plus souvent que prévu ?"
                ready={settings.data?.coach_ready}
                onChanged={reload}
              />
            </>
          )}
        </div>
      </div>
    </div>
  );
}

/** L'adversaire qui a mis le plus de jetons : c'est de lui que dépend la main. */
function mainRival(hand: Hand): number {
  const invested = new Map<number, number>();
  for (const { player_id, amount_bb } of hand.actions) {
    invested.set(player_id, (invested.get(player_id) ?? 0) + amount_bb);
  }
  const rivals = hand.players.filter((player) => !player.is_hero);
  return rivals.reduce((best, player) =>
    (invested.get(player.player_id) ?? 0) > (invested.get(best.player_id) ?? 0) ? player : best,
  ).player_id;
}
