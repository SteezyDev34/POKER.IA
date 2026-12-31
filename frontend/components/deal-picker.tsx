"use client";

import { useState } from "react";
import type { Hand } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { Card, Cards } from "./cards";
import { Notice } from "./notice";

const RANKS = [..."AKQJT98765432"];
const SUITS = [..."shdc"];

/** Ce qui est absent est laissé à l'application. */
export interface Deal {
  cards?: string;
  button_seat?: number;
}

interface Props {
  handId: number;
  /** Siège du bouton proposé. Absent : celui de la vraie main. */
  button?: number;
  busy: boolean;
  onDeal: (deal: Deal) => void;
}

/** Choix des deux cartes du héros, puis du joueur au bouton, pour une nouvelle donne. */
export function DealPicker({ handId, button, busy, onDeal }: Props) {
  const { data: hand, error } = useApi<Hand>(`/hands/${handId}`);
  const [seat, setSeat] = useState<number>();
  const [chosen, setChosen] = useState<string[]>([]);

  function toggle(card: string) {
    setChosen((last) =>
      // Une troisième carte remplace la plus ancienne.
      last.includes(card) ? last.filter((item) => item !== card) : [...last, card].slice(-2),
    );
  }

  const players = hand?.players.toSorted((a, b) => a.seat - b.seat) ?? [];
  // Siège du bouton vide : le dernier joueur avant les blindes en joue le rôle.
  const usual = button ?? hand?.button_seat ?? 0;
  const proposed = (players.findLast((player) => player.seat <= usual) ?? players.at(-1))?.seat;
  const button_seat = seat ?? proposed;

  return (
    <div className="card-picker">
      <p>
        <b>1. Tes deux cartes</b> {chosen.length > 0 && <Cards cards={chosen.join(" ")} />}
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
      <p>
        <b>2. Qui est au bouton ?</b>
      </p>
      {error && <Notice tone="error">{error}</Notice>}
      <div className="turn-actions button-choice">
        {players.map((player) => (
          <button
            key={player.player_id}
            type="button"
            aria-pressed={player.seat === button_seat}
            onClick={() => setSeat(player.seat)}
          >
            {player.is_hero ? "Toi" : player.pseudo}
          </button>
        ))}
      </div>
      <div className="turn-actions">
        <button
          type="button"
          className="primary"
          onClick={() => onDeal({ cards: chosen.join(" "), button_seat })}
          disabled={busy || chosen.length < 2}
        >
          Jouer cette main
        </button>
        <button type="button" onClick={() => onDeal({ button_seat })} disabled={busy}>
          Cartes au hasard
        </button>
      </div>
      <small className="muted">
        Les blindes et les positions suivent le bouton. Le board et les cartes adverses sont tirés au hasard.
      </small>
    </div>
  );
}
