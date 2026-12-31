"use client";

import { useState } from "react";
import type { RangeAction, RangeBook, RangeChart, RangePosition } from "@/lib/api";
import { bb, percent } from "@/lib/format";
import { combos, GRID, spotsOf } from "@/lib/ranges";
import { useApi } from "@/lib/use-api";
import { Notice } from "./notice";

const POSITIONS: [RangePosition, string][] = [
  ["UTG", "premier à parler"],
  ["HJ", "hijack"],
  ["CO", "cutoff"],
  ["BTN", "bouton"],
  ["SB", "petite blinde"],
  ["BB", "grosse blinde"],
];

const ACTIONS: Record<RangeAction, { label: string; tone: string }> = {
  open: { label: "Relancer", tone: "raise" },
  "3bet": { label: "Sur-relancer (3-bet)", tone: "reraise" },
  call: { label: "Payer", tone: "call" },
  defend: { label: "Défendre (payer ou sur-relancer)", tone: "call" },
};

const situation = (versus: RangePosition | null) =>
  versus ? `${versus} a relancé` : "Personne n'a relancé avant toi";

export function RangesScreen() {
  const { data: book, error } = useApi<RangeBook>("/ranges");
  const [position, setPosition] = useState<RangePosition>("UTG");
  const [chosen, setChosen] = useState<RangePosition | null>(null);

  const spots = book ? spotsOf(book.charts, position) : [];
  const spot = spots.find(({ versus }) => versus === chosen) ?? spots[0];

  return (
    <div className="ranges stack">
      <h1>Ranges préflop</h1>
      <p className="muted">
        Les mains à jouer selon ta position, en cash game à 6 joueurs avec 100 bb.
      </p>
      {error && <Notice tone="error">{error}</Notice>}
      {book?.provisional && (
        <Notice tone="info">
          Ranges provisoires, tirées de tableaux publics. Celles de tes formations les remplaceront.
        </Notice>
      )}
      {book && (
        <section className="card">
          <div className="tabs" role="group" aria-label="Position">
            {POSITIONS.map(([name, meaning]) => (
              <button
                key={name}
                type="button"
                aria-pressed={name === position}
                onClick={() => {
                  setPosition(name);
                  setChosen(null);
                }}
              >
                {name}
                <span>{meaning}</span>
              </button>
            ))}
          </div>
          {spots.length > 1 && (
            <div className="tabs" role="group" aria-label="Situation">
              {spots.map(({ versus }) => (
                <button
                  key={versus ?? ""}
                  type="button"
                  aria-pressed={versus === spot.versus}
                  onClick={() => setChosen(versus)}
                >
                  {situation(versus)}
                </button>
              ))}
            </div>
          )}
          {spot ? (
            <Chart position={position} versus={spot.versus} actions={spot.actions} />
          ) : (
            <p className="empty">Aucune range enregistrée pour cette position.</p>
          )}
        </section>
      )}
    </div>
  );
}

function Chart({
  position,
  versus,
  actions,
}: {
  position: RangePosition;
  versus: RangePosition | null;
  actions: RangeChart[];
}) {
  const actionOf = new Map(
    actions.flatMap(({ action, hands }) => hands.map((hand) => [hand, action] as const)),
  );
  const { source } = actions[0];
  return (
    <>
      <h2>
        {position} · {situation(versus)}
      </h2>
      <ul className="range-legend">
        {actions.map(({ action, size_bb, hands }) => (
          <li key={action}>
            <span className={`swatch ${ACTIONS[action].tone}`} />
            {ACTIONS[action].label}
            {size_bb !== null && ` à ${bb(size_bb)}`} : {percent((100 * combos(hands)) / 1326)} des
            mains
          </li>
        ))}
        <li>
          <span className="swatch" />
          Se coucher
        </li>
      </ul>
      <table className="range-grid" aria-label={`Mains à jouer, ${position}, ${situation(versus)}`}>
        <tbody>
          {GRID.map((row) => (
            <tr key={row[0]}>
              {row.map((hand) => {
                const action = actionOf.get(hand);
                const label = action ? ACTIONS[action].label : "Se coucher";
                return (
                  <td
                    key={hand}
                    className={action && ACTIONS[action].tone}
                    title={`${hand} : ${label}`}
                    aria-label={`${hand} : ${label}`}
                  >
                    <HandCards hand={hand} />
                    <span className="hand-name">{hand}</span>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="small muted hand-name">
        s : deux cartes de la même couleur (au-dessus de la diagonale). o : couleurs différentes (en
        dessous). T : 10.
      </p>
      <p className="small muted hand-cards-note">
        Deux piques : deux cartes de la même couleur, quelle qu&apos;elle soit (au-dessus de la
        diagonale). Un pique et un cœur : deux couleurs différentes (en dessous).
      </p>
      {position === "BB" && (
        <p className="small muted">
          Contre une relance venue d&apos;UTG, HJ ou CO, il faut défendre nettement moins de mains.
        </p>
      )}
      <p className="small muted">
        Source : <a href={source.url} target="_blank" rel="noreferrer">{source.name}</a>. {source.note}
      </p>
    </>
  );
}

/** Les deux cartes d'une case. Le cœur et le pique représentent toutes les couleurs. */
function HandCards({ hand }: { hand: string }) {
  const suits = hand.endsWith("s") ? ["s", "s"] : ["s", "h"];
  return (
    <span className="hand-cards" aria-hidden="true">
      {suits.map((suit, index) => (
        <span key={index} className={`hand-card suit-${suit}`}>
          <b>{hand[index] === "T" ? "10" : hand[index]}</b>
          <span>{suit === "s" ? "♠" : "♥"}</span>
        </span>
      ))}
    </span>
  );
}
