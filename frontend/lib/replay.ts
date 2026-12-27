import type { Action, Hand, Street } from "./api";

export interface SeatState {
  stack: number;
  /** Mise devant le joueur, sur la street en cours. */
  bet: number;
  folded: boolean;
}

export interface Frame {
  street: Street;
  board: string[];
  /** Mises en cours comprises. */
  pot: number;
  seats: Record<number, SeatState>;
  /** Action qui vient d'être faite. */
  action: Action | null;
  /** Joueur dont c'est le tour. */
  toAct: number | null;
  end: boolean;
}

export interface Replay {
  frames: Frame[];
  /** Pour chaque action de la main, le moment où elle vient d'être faite. */
  actionFrames: number[];
  /** Pour chaque décision du héros, le moment où il doit parler. */
  decisionFrames: number[];
}

const BOARD_CARDS: Record<Street, number> = { preflop: 0, flop: 3, turn: 4, river: 5 };
const STREETS = Object.keys(BOARD_CARDS) as Street[];
const FORCED = new Set(["ante", "small_blind", "big_blind", "extra_blind"]);

export const isForced = (action: Action) => FORCED.has(action.type);

/** Découpe la main en moments : blindes posées, chaque action, chaque carte, puis la fin. */
export function buildReplay(hand: Hand): Replay {
  const board = hand.board ? hand.board.split(" ") : [];
  const heroId = hand.players.find((player) => player.is_hero)?.player_id;
  const frames: Frame[] = [];
  const actionFrames: number[] = [];
  const decisionFrames: number[] = [];

  let street: Street = "preflop";
  let pot = 0;
  let seats: Record<number, SeatState> = Object.fromEntries(
    hand.players.map(({ player_id, stack_bb }) => [
      player_id,
      { stack: stack_bb, bet: 0, folded: false },
    ]),
  );

  function push(action: Action | null = null, end = false) {
    const cards = board.slice(0, BOARD_CARDS[street]);
    frames.push({ street, board: cards, pot, seats, action, toAct: null, end });
  }
  function deal(next: Street) {
    street = next;
    seats = Object.fromEntries(
      Object.entries(seats).map(([id, seat]) => [id, { ...seat, bet: 0 }]),
    );
    push();
  }
  function apply(action: Action) {
    const seat = seats[action.player_id];
    pot += action.amount_bb;
    seats = {
      ...seats,
      [action.player_id]: {
        stack: seat.stack - action.amount_bb,
        bet: action.street_total_bb,
        folded: action.type === "fold",
      },
    };
  }

  const blinds = hand.actions.filter(isForced);
  blinds.forEach(apply);
  push();
  for (const action of hand.actions) {
    if (isForced(action)) {
      actionFrames.push(0);
      continue;
    }
    if (action.street !== street) deal(action.street);
    frames[frames.length - 1].toAct = action.player_id;
    if (action.player_id === heroId) decisionFrames.push(frames.length - 1);
    apply(action);
    push(action);
    actionFrames.push(frames.length - 1);
  }

  // Tout le monde à tapis : les cartes restantes tombent sans action.
  for (const next of STREETS.slice(STREETS.indexOf(street) + 1)) {
    if (board.length >= BOARD_CARDS[next]) deal(next);
  }
  seats = Object.fromEntries(
    hand.players.map(({ player_id, stack_bb, result_bb }) => [
      player_id,
      { stack: stack_bb + result_bb, bet: 0, folded: seats[player_id].folded },
    ]),
  );
  pot = hand.pot_bb;
  push(null, true);
  return { frames, actionFrames, decisionFrames };
}
