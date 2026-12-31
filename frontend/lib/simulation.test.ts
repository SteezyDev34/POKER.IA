import assert from "node:assert/strict";
import { test } from "node:test";
import type { Simulation } from "./api.ts";
import { nextButton, parseAmount, simulationFrame } from "./simulation.ts";

const simulation = {
  street: "flop",
  board: "As 9c 4h",
  pot_bb: 6,
  finished: false,
  turn: { player_id: 1 },
  players: [
    { player_id: 1, stack_bb: 100, result_bb: 0 },
    { player_id: 2, stack_bb: 100, result_bb: 0 },
  ],
  seats: [
    { player_id: 1, stack_bb: 97, bet_bb: 0, folded: false },
    { player_id: 2, stack_bb: 97, bet_bb: 2, folded: false },
  ],
  actions: [{ player_id: 2, type: "call", street: "preflop" }],
} as unknown as Simulation;

test("la table montre les mises en cours et le joueur qui doit parler", () => {
  const frame = simulationFrame(simulation);
  assert.deepEqual(frame.board, ["As", "9c", "4h"]);
  assert.deepEqual(frame.seats[2], { stack: 97, bet: 2, folded: false });
  assert.equal(frame.toAct, 1);
  // L'action date de la street précédente.
  assert.equal(frame.action, null);
});

test("à la fin, chacun repart avec son gain ou sa perte", () => {
  const players = simulation.players.map((player, index) => ({
    ...player,
    result_bb: index ? -5 : 5,
  }));
  const frame = simulationFrame({ ...simulation, players, finished: true, turn: null });
  assert.deepEqual([frame.seats[1].stack, frame.seats[2].stack], [105, 95]);
  assert.equal(frame.end, true);
});

test("un montant s'écrit avec une virgule ou un point", () => {
  assert.equal(parseAmount(" 7,5 "), 7.5);
  assert.equal(parseAmount("7.5"), 7.5);
  for (const wrong of ["", "abc", "0", "-3"]) assert.equal(parseAmount(wrong), null);
});

test("le bouton passe au joueur suivant et saute les sièges vides", () => {
  const players = [5, 1, 3].map((seat) => ({ seat })) as Simulation["players"];
  assert.equal(nextButton({ players, button_seat: 1 }), 3);
  assert.equal(nextButton({ players, button_seat: 5 }), 1);
});
