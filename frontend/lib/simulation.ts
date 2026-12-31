import type { Simulation } from "./api";
import { isForced, type Frame } from "./replay.ts";

/** La simulation telle que la table sait la dessiner. */
export function simulationFrame(simulation: Simulation): Frame {
  const { finished, street, board, pot_bb, turn, seats, players, actions } = simulation;
  const last = actions.at(-1);
  // Une action de la street précédente n'a plus sa place à côté des nouvelles cartes.
  const shown = last && !finished && !isForced(last) && last.street === street ? last : null;
  return {
    street,
    board: board ? board.split(" ") : [],
    pot: pot_bb,
    seats: Object.fromEntries(
      seats.map(({ player_id, stack_bb, bet_bb, folded }) => {
        const player = players.find((item) => item.player_id === player_id)!;
        const stack = finished ? player.stack_bb + player.result_bb : stack_bb;
        return [player_id, { stack, bet: finished ? 0 : bet_bb, folded }];
      }),
    ),
    action: shown,
    toAct: turn?.player_id ?? null,
    end: finished,
  };
}

/** Le coup est allé jusqu'au flop : il peut se rejouer avec un autre board. */
export const canChangeBoard = ({ mode, finished, board }: Simulation) =>
  mode === "deal" && finished && board !== "";

/** Siège du bouton à la donne suivante : le prochain joueur de la table. */
export function nextButton({ players, button_seat }: Pick<Simulation, "players" | "button_seat">) {
  const seats = players.map((player) => player.seat).sort((a, b) => a - b);
  return seats.find((seat) => seat > button_seat) ?? seats[0];
}

/** Lit « 7,5 » ou « 7.5 ». Null si ce n'est pas un montant. */
export function parseAmount(text: string): number | null {
  const value = Number(text.trim().replace(",", "."));
  return text.trim() && Number.isFinite(value) && value > 0 ? value : null;
}
