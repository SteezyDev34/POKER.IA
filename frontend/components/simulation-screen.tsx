"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  messageOf,
  post,
  type ActionType,
  type Settings,
  type Simulation,
  type SimulationCoach,
  type TablePlayer,
} from "@/lib/api";
import { describeAction, STREET_NAMES } from "@/lib/format";
import { isForced } from "@/lib/replay";
import { canChangeBoard, nextButton, simulationFrame } from "@/lib/simulation";
import { useApi } from "@/lib/use-api";
import { AdvicePanel } from "./advice-panel";
import { Chat } from "./chat";
import { DealPicker } from "./deal-picker";
import { Result } from "./home";
import { MoneyProvider, UnitSwitch, useMoney } from "./money";
import { Notice } from "./notice";
import { PlayerPanel } from "./player-panel";
import { PokerTable } from "./poker-table";
import { TurnPanel } from "./turn-panel";

const POLL_MS = 3000;

export function SimulationScreen({ id }: { id: string }) {
  const { data, error } = useApi<Simulation>(`/simulations/${id}`);
  if (error && !data) {
    return (
      <Notice tone="error">
        {error} <Link href="/simulateur">Revenir au simulateur</Link>
      </Notice>
    );
  }
  return data ? (
    <MoneyProvider bigBlind={data.big_blind} currency={data.currency}>
      <Play initial={data} />
    </MoneyProvider>
  ) : null;
}

function Play({ initial }: { initial: Simulation }) {
  const router = useRouter();
  const money = useMoney();
  const [simulation, setSimulation] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [chosenId, setChosenId] = useState<number>();
  const [picking, setPicking] = useState(false);
  const [allHands, setAllHands] = useState(false);

  const path = `/simulations/${simulation.id}`;
  const settings = useApi<Settings>("/settings");
  const coach = useApi<SimulationCoach>(`${path}/coach`);
  const players = useApi<TablePlayer[]>(
    `/hands/${simulation.hand_id}/players?all_hands=${allHands}`,
  );

  // Une demande lancée avant un rechargement de la page continue : attendre son résultat.
  const { reload } = coach;
  const waiting = coach.data !== undefined && (coach.data.running || coach.data.pending_question !== null);
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(reload, POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, reload]);

  async function change(action: string, body?: unknown) {
    setBusy(true);
    setError(undefined);
    try {
      const next = await post<Simulation>(`${path}/${action}`, body);
      if (next.id !== simulation.id) {
        router.push(`/simulateur/${next.id}`);
        return;
      }
      setSimulation(next);
      setChosenId(undefined);
      reload();
    } catch (failure) {
      setError(messageOf(failure));
    }
    setBusy(false);
  }
  const play = (type: ActionType, total: number | null = null) =>
    change("actions", { step: simulation.actions.length, type, total_bb: total });

  const { turn, actions } = simulation;
  const hero = simulation.players.find((player) => player.is_hero)!;
  const speaker = simulation.players.find((player) => player.player_id === turn?.player_id);
  const selectedId = chosenId ?? defaultRival(simulation);
  return (
    <div className="stack">
      <div className="review-header">
        <Link href="/simulateur">← Simulateur</Link>
        <h1>
          {simulation.title ?? (simulation.mode === "deal" ? "Nouvelle donne" : "Coup rejoué")}
        </h1>
        <span className="badge neutral">Simulation</span>
        <Link href={`/mains/${simulation.hand_id}`}>Main d&apos;origine</Link>
        {simulation.finished && <Result value={hero.result_bb} />}
        <UnitSwitch bigBlind={simulation.big_blind} currency={simulation.currency} />
      </div>
      <div className="review">
        <div className="stack">
          <section className="card">
            <PokerTable
              hand={simulation}
              frame={simulationFrame(simulation)}
              selectedId={selectedId}
              onSelect={setChosenId}
            />
            {turn && speaker && (
              <TurnPanel
                // Un nouveau tour ou une autre unité efface le montant déjà tapé.
                key={`${actions.length}-${money.unit}`}
                turn={turn}
                name={speaker.is_hero ? null : `${speaker.pseudo} (${speaker.position})`}
                busy={busy}
                onPlay={play}
              />
            )}
            {simulation.needs_board && (
              <BoardChoice
                title="Quel board ?"
                simulation={simulation}
                busy={busy}
                onChoose={(index) => change("board", { index })}
              />
            )}
            {simulation.finished && <Ending simulation={simulation} />}
            {canChangeBoard(simulation) && (
              <BoardChoice
                title="Rejouer avec un autre board"
                simulation={simulation}
                random
                busy={busy}
                onChoose={(index) => change("board", { index })}
              />
            )}
            {error && <Notice tone="error">{money.text(error)}</Notice>}
            <div className="replay-controls">
              <button
                type="button"
                onClick={() => change("rewind", { keep: actions.length - 1 })}
                disabled={busy || actions.length === simulation.start}
              >
                ↶ Annuler la dernière action
              </button>
              <button
                type="button"
                onClick={() => change("rewind", { keep: simulation.start })}
                disabled={busy || actions.length === simulation.start}
              >
                Recommencer
              </button>
              <button
                type="button"
                onClick={() => change("next", {})}
                disabled={busy}
              >
                Donne au hasard
              </button>
              <button
                type="button"
                className={simulation.finished ? "primary" : undefined}
                onClick={() => setPicking(!picking)}
                aria-expanded={picking}
                disabled={busy}
              >
                Donne suivante →
              </button>
            </div>
            {picking && (
              <DealPicker
                handId={simulation.hand_id}
                button={nextButton(simulation)}
                busy={busy}
                onDeal={(deal) => change("next", deal)}
              />
            )}
            <Log simulation={simulation} />
          </section>
          <PlayerPanel
            hand={simulation}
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
            <AdvicePanel
              simulation={simulation}
              state={coach.data}
              ready={settings.data?.coach_ready}
              busy={busy}
              onPlay={play}
              onChanged={reload}
            />
          )}
          {coach.data?.advices.some((advice) => advice.step === actions.length) && (
            <Chat
              key={actions.length}
              path={`${path}/coach/questions/stream`}
              exchanges={coach.data.exchanges.filter(({ step }) => step === actions.length)}
              pendingQuestion={coach.data.pending_question}
              label="Ta question sur ce conseil"
              placeholder="Pourquoi ne pas relancer plus cher ?"
              ready={settings.data?.coach_ready}
              onChanged={reload}
            />
          )}
        </div>
      </div>
    </div>
  );
}

interface BoardChoiceProps {
  title: string;
  simulation: Simulation;
  /** Propose aussi un board au hasard. */
  random?: boolean;
  busy: boolean;
  /** Null : au hasard. */
  onChoose: (index: number | null) => void;
}

/** Boards préparés, par leur nom : leurs cartes restent cachées jusqu'au flop. */
function BoardChoice({ title, simulation, random = false, busy, onChoose }: BoardChoiceProps) {
  return (
    <div className="turn-panel">
      <p className="turn-title">
        <b>{title}</b>
        {random && <span className="muted"> Mêmes cartes, mêmes actions préflop.</span>}
      </p>
      <div className="turn-actions">
        {simulation.boards.map(
          (label, index) =>
            index !== simulation.board_index && (
              <button key={label} type="button" onClick={() => onChoose(index)} disabled={busy}>
                {label}
              </button>
            ),
        )}
        {random && (
          <button type="button" onClick={() => onChoose(null)} disabled={busy}>
            Au hasard
          </button>
        )}
      </div>
    </div>
  );
}

function Ending({ simulation }: { simulation: Simulation }) {
  const drawn = simulation.players.some((player) => player.cards && !player.real_cards);
  return (
    <p className="turn-title">
      <b>Main terminée.</b>{" "}
      {simulation.showdown
        ? simulation.mode === "replay" && drawn
          ? "Les cartes qu'on ne connaissait pas ont été tirées au hasard : elles ne collent pas forcément aux actions."
          : simulation.mode === "deal" &&
            "Les cartes adverses sont tirées au hasard : elles ne collent pas forcément aux actions."
        : "Tous les autres se sont couchés."}{" "}
      <span className="muted">Résultat sans rake.</span>
    </p>
  );
}

function Log({ simulation }: { simulation: Simulation }) {
  const { amount } = useMoney();
  const heroId = simulation.players.find((player) => player.is_hero)?.player_id;
  const played = simulation.actions.filter((action) => !isForced(action));
  const streets = [...new Set(played.map((action) => action.street))];
  return (
    <ol className="action-log">
      {streets.map((street) => (
        <li key={street}>
          <h3>{STREET_NAMES[street]}</h3>
          <div>
            {played
              .filter((action) => action.street === street)
              .map((action, index) => (
                <span key={index} className={action.player_id === heroId ? "hero" : undefined}>
                  {action.player_id === heroId ? "Toi" : action.pseudo} :{" "}
                  {describeAction(action, amount)}
                </span>
              ))}
          </div>
        </li>
      ))}
    </ol>
  );
}

/** Le joueur qui doit parler ; au tour du héros, le dernier adversaire resté dans le coup. */
function defaultRival({ turn, players, actions, seats }: Simulation): number {
  if (turn && !turn.is_hero) return turn.player_id;
  const alive = new Set(seats.filter((seat) => !seat.folded).map((seat) => seat.player_id));
  const rivals = players.filter((player) => !player.is_hero);
  const last = actions.findLast(
    ({ player_id }) => alive.has(player_id) && rivals.some((rival) => rival.player_id === player_id),
  );
  return last?.player_id ?? rivals[0].player_id;
}
