"use client";

import Link from "next/link";
import type { HandPage, SimulationSummary } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { Cards } from "./cards";
import { ExerciseList } from "./exercise-list";
import { Notice } from "./notice";
import { StartSimulation } from "./start-simulation";

export function SimulatorScreen() {
  const hands = useApi<HandPage>("/hands?page_size=10");
  const simulations = useApi<SimulationSummary[]>("/simulations");
  const playable = hands.data?.hands.filter((hand) => hand.position !== null);
  return (
    <div className="stack">
      <h1>Simulateur</h1>
      <ExerciseList />
      <section className="card">
        <h2>Choisir une main de ton historique</h2>
        <p>
          Ses joueurs passent à la table avec leurs stacks et leurs profils. Tu valides ensuite
          l&apos;action de chacun, et le coach compare tes possibilités quand c&apos;est ton tour.
        </p>
        <p className="muted">
          « Rejouer ce coup » garde tes cartes et le board de la vraie main. « Nouvelle donne »
          te laisse choisir les cartes et le bouton, ou les tire au hasard.
        </p>
        {hands.error && <Notice tone="error">{hands.error}</Notice>}
        {playable?.length === 0 && (
          <p className="empty">
            Aucune main pour l&apos;instant : <Link href="/">importe tes historiques</Link>.
          </p>
        )}
        <ul className="simulation-list">
          {playable?.map((hand) => (
            <li key={hand.id}>
              <Link href={`/mains/${hand.id}`}>{formatDate(hand.date)}</Link>
              <b>{hand.position}</b>
              {hand.cards && <Cards cards={hand.cards} />}
              {hand.board && <Cards cards={hand.board} />}
              <StartSimulation handId={hand.id} />
            </li>
          ))}
        </ul>
        {hands.data && hands.data.total > 10 && (
          <p>
            Pour une main plus ancienne, ou pour commencer au milieu d&apos;un coup, ouvre-la depuis{" "}
            <Link href="/">Mes mains</Link>.
          </p>
        )}
      </section>
      {simulations.error && <Notice tone="error">{simulations.error}</Notice>}
      {simulations.data && simulations.data.length > 0 && (
        <section className="card">
          <h2>Dernières simulations</h2>
          <ul className="simulation-list">
            {simulations.data.map((simulation) => (
              <li key={simulation.id}>
                <Link href={`/simulateur/${simulation.id}`}>
                  {formatDate(simulation.created_at)}
                </Link>
                {simulation.title ? (
                  // Les cartes dévoileraient l'exercice à qui ne l'a pas encore fait.
                  <b>{simulation.title}</b>
                ) : (
                  <>
                    <b>{simulation.position}</b>
                    <Cards cards={simulation.cards} />
                    {simulation.board && <Cards cards={simulation.board} />}
                  </>
                )}
                <span className="muted">
                  {simulation.title
                    ? "Exercice"
                    : simulation.mode === "deal"
                      ? "Nouvelle donne"
                      : "Coup rejoué"}{" "}
                  ·{" "}
                  {simulation.finished ? "terminée" : "en cours"}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
