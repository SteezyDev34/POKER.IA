"use client";

import { useState } from "react";
import { Card, Cards } from "./cards";

const RANKS = [..."AKQJT98765432"];
const SUITS = [..."shdc"];

interface Props {
  busy: boolean;
  /** Null : cartes au hasard. */
  onDeal: (cards: string | null) => void;
}

/** Choix des deux cartes du héros pour une nouvelle donne. */
export function CardPicker({ busy, onDeal }: Props) {
  const [chosen, setChosen] = useState<string[]>([]);

  function toggle(card: string) {
    setChosen((last) =>
      // Une troisième carte remplace la plus ancienne.
      last.includes(card) ? last.filter((item) => item !== card) : [...last, card].slice(-2),
    );
  }

  return (
    <div className="card-picker">
      <p>
        <b>Choisis tes deux cartes</b> {chosen.length > 0 && <Cards cards={chosen.join(" ")} />}
      </p>
      <div className="card-grid">
        {SUITS.flatMap((suit) =>
          RANKS.map((rank) => (
            <button
              key={rank + suit}
              type="button"
              aria-pressed={chosen.includes(rank + suit)}
              onClick={() => toggle(rank + suit)}
            >
              <Card card={rank + suit} />
            </button>
          )),
        )}
      </div>
      <div className="turn-actions">
        <button
          type="button"
          className="primary"
          onClick={() => onDeal(chosen.join(" "))}
          disabled={busy || chosen.length < 2}
        >
          Jouer cette main
        </button>
        <button type="button" onClick={() => onDeal(null)} disabled={busy}>
          Au hasard
        </button>
      </div>
      <small className="muted">
        Nouvelle donne, mêmes joueurs. Le board et les cartes adverses sont tirés au hasard.
      </small>
    </div>
  );
}
