"use client";

import { useState } from "react";
import type { Hand } from "@/lib/api";
import { dealOf, NO_CARDS, pickCard, SLOT_GROUPS, type Slots } from "@/lib/deal";
import { useApi } from "@/lib/use-api";
import { Card } from "./cards";
import { Notice } from "./notice";

const RANKS = [..."AKQJT98765432"];
const SUITS = [..."shdc"];

/** Ce qui est absent est laissé à l'application. */
export interface Deal {
  cards?: string;
  board?: Slots;
  button_seat?: number;
}

interface Props {
  handId: number;
  /** Siège du bouton proposé. Absent : celui de la vraie main. */
  button?: number;
  busy: boolean;
  onDeal: (deal: Deal) => void;
}

/**
 * Choix des cartes du héros, du board et du joueur au bouton, avant une nouvelle donne.
 *
 * Le board ne se choisit qu'ici : saisi au fil du coup, il ferait du simulateur une aide en temps réel.
 */
export function DealPicker({ handId, button, busy, onDeal }: Props) {
  const { data: hand, error } = useApi<Hand>(`/hands/${handId}`);
  const [seat, setSeat] = useState<number>();
  const [picking, setPicking] = useState({ slots: NO_CARDS, active: 0 });
  const { slots, active } = picking;

  const players = hand?.players.toSorted((a, b) => a.seat - b.seat) ?? [];
  // Siège du bouton vide : le dernier joueur avant les blindes en joue le rôle.
  const usual = button ?? hand?.button_seat ?? 0;
  const proposed = (players.findLast((player) => player.seat <= usual) ?? players.at(-1))?.seat;
  const button_seat = seat ?? proposed;

  return (
    <div className="card-picker">
      <p>
        <b>1. Les cartes</b> <span className="muted">Une case vide est tirée au hasard.</span>
      </p>
      <div className="card-slots">
        {SLOT_GROUPS.map((group) => (
          <div key={group.name} role="group" aria-label={group.name}>
            <small className="muted">{group.name}</small>
            <span>
              {group.slots.map((slot) => {
                const card = slots[slot];
                return (
                  <button
                    key={slot}
                    type="button"
                    aria-pressed={slot === active}
                    aria-label={card ? undefined : "Carte au hasard"}
                    onClick={() => setPicking({ slots, active: slot })}
                  >
                    {card ? <Card card={card} /> : <span className="playing-card no-card">?</span>}
                  </button>
                );
              })}
            </span>
          </div>
        ))}
      </div>
      <div className="card-grid">
        {SUITS.flatMap((suit) =>
          RANKS.map((rank) => (
            <button
              key={rank + suit}
              type="button"
              aria-pressed={slots.includes(rank + suit)}
              onClick={() => setPicking(pickCard(picking, rank + suit))}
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
          onClick={() => onDeal({ ...dealOf(slots), button_seat })}
          disabled={busy}
        >
          Jouer cette main
        </button>
        <button
          type="button"
          onClick={() => setPicking({ slots: NO_CARDS, active: 0 })}
          disabled={busy || slots.every((card) => card === null)}
        >
          Effacer les cartes
        </button>
      </div>
      <small className="muted">
        Les blindes et les positions suivent le bouton. Les cartes adverses sont tirées au hasard. Le board
        ne peut plus être changé une fois la main lancée.
      </small>
    </div>
  );
}
