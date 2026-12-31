"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { messageOf, post, type Exercise, type Hand } from "@/lib/api";
import { dealOf, NO_CARDS, pickCard, SLOT_GROUPS, type Slots } from "@/lib/deal";
import { useApi } from "@/lib/use-api";
import { Card } from "./cards";
import { Notice } from "./notice";

const RANKS = [..."AKQJT98765432"];
const SUITS = [..."shdc"];

const MAX_BOARDS = 6;

interface PreparedBoard {
  label: string;
  cards: Slots;
}

const newBoard = (number: number): PreparedBoard => ({
  label: `Board ${number}`,
  cards: NO_CARDS.slice(2),
});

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
  const [held, setHeld] = useState(NO_CARDS.slice(0, 2));
  // Hors d'un exercice, il n'y a qu'un board.
  const [boards, setBoards] = useState([newBoard(1)]);
  const [current, setCurrent] = useState(0);
  const [active, setActive] = useState(0);
  const [preparing, setPreparing] = useState(false);
  const slots = [...held, ...boards[current].cards];

  function setPicking(next: { slots: Slots; active: number }) {
    setHeld(next.slots.slice(0, 2));
    changeBoard({ cards: next.slots.slice(2) });
    setActive(next.active);
  }
  const changeBoard = (changes: Partial<PreparedBoard>) =>
    setBoards(boards.with(current, { ...boards[current], ...changes }));
  function openBoard(index: number) {
    setCurrent(index);
    setActive(2);
  }
  function togglePreparing() {
    setPreparing(!preparing);
    // Une donne simple n'a qu'un board : celui qui est affiché.
    setBoards([boards[current]]);
    setCurrent(0);
  }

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
      {preparing && (
        <BoardTabs
          boards={boards}
          current={current}
          onOpen={openBoard}
          onRename={(label) => changeBoard({ label })}
          onAdd={() => {
            // Le premier numéro libre, si un board a été retiré entre-temps.
            const numbers = boards.map((_, index) => index + 2);
            const free = numbers.find((n) => boards.every(({ label }) => label !== `Board ${n}`))!;
            setBoards([...boards, newBoard(free)]);
            openBoard(boards.length);
          }}
          onRemove={() => {
            setBoards(boards.toSpliced(current, 1));
            openBoard(Math.max(0, current - 1));
          }}
        />
      )}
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
              onClick={() => setPicking(pickCard({ slots, active }, rank + suit))}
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
      {preparing && button_seat !== undefined && (
        <SaveExercise
          handId={handId}
          exercise={{
            button_seat,
            cards: dealOf(slots).cards,
            boards: boards.map(({ label, cards }) => ({ label, cards })),
          }}
        />
      )}
      <div className="turn-actions">
        {!preparing && (
          <button
            type="button"
            className="primary"
            onClick={() => onDeal({ ...dealOf(slots), button_seat })}
            disabled={busy}
          >
            Jouer cette main
          </button>
        )}
        <button
          type="button"
          onClick={() => setPicking({ slots: NO_CARDS, active: 0 })}
          disabled={busy || slots.every((card) => card === null)}
        >
          Effacer les cartes
        </button>
        <button type="button" onClick={togglePreparing} aria-pressed={preparing}>
          {preparing ? "Revenir à une donne simple" : "En faire un exercice"}
        </button>
      </div>
      <small className="muted">
        Les blindes et les positions suivent le bouton. Les cartes adverses sont tirées au hasard. Le board
        ne peut plus être changé une fois la main lancée.
      </small>
    </div>
  );
}

interface BoardTabsProps {
  boards: PreparedBoard[];
  current: number;
  onOpen: (index: number) => void;
  onRename: (label: string) => void;
  onAdd: () => void;
  onRemove: () => void;
}

/** Boards d'un exercice : un seul est affiché à la fois dans les cases. */
function BoardTabs({ boards, current, onOpen, onRename, onAdd, onRemove }: BoardTabsProps) {
  return (
    <>
      <div className="turn-actions button-choice" role="group" aria-label="Boards préparés">
        {boards.map(({ label }, index) => (
          <button
            key={index}
            type="button"
            aria-pressed={index === current}
            onClick={() => onOpen(index)}
          >
            {label || "Sans nom"}
          </button>
        ))}
        {boards.length < MAX_BOARDS && (
          <button type="button" onClick={onAdd}>
            + Ajouter un board
          </button>
        )}
      </div>
      <div className="turn-actions">
        <label className="inline">
          Nom de ce board
          <input
            value={boards[current].label}
            maxLength={40}
            onChange={(event) => onRename(event.target.value)}
          />
        </label>
        {boards.length > 1 && (
          <button type="button" onClick={onRemove}>
            Retirer ce board
          </button>
        )}
      </div>
      <small className="muted">
        Ce nom s&apos;affiche au moment du flop, quand tu choisis le board : évite d&apos;y dévoiler
        la turn ou la river.
      </small>
    </>
  );
}

interface SaveExerciseProps {
  handId: number;
  exercise: { button_seat: number; cards?: string; boards: PreparedBoard[] };
}

function SaveExercise({ handId, exercise }: SaveExerciseProps) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<string>();
  const [error, setError] = useState<string>();
  const named = name.trim() && exercise.boards.every((board) => board.label.trim());

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!named || busy) return;
    setBusy(true);
    setError(undefined);
    setSaved(undefined);
    try {
      const { name: kept } = await post<Exercise>(`/hands/${handId}/exercises`, {
        name,
        ...exercise,
      });
      setSaved(kept);
      setName("");
    } catch (failure) {
      setError(messageOf(failure));
    }
    setBusy(false);
  }

  return (
    <>
      <form className="turn-actions" onSubmit={save}>
        <label className="inline">
          Nom de l&apos;exercice
          <input value={name} maxLength={80} onChange={(event) => setName(event.target.value)} />
        </label>
        <button type="submit" className="primary" disabled={busy || !named}>
          Enregistrer l&apos;exercice
        </button>
      </form>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && (
        <Notice tone="info">
          « {saved} » est enregistré. Lance-le depuis la page{" "}
          <Link href="/simulateur">Simulateur</Link>.
        </Notice>
      )}
    </>
  );
}
