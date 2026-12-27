import assert from "node:assert/strict";
import { test } from "node:test";
import type { Action, Hand } from "./api";
import { buildReplay } from "./replay.ts";

type Move = [Action["street"], number, Action["type"], number, number];

/** Main fabriquée : le joueur 1 est le héros. */
function makeHand(moves: Move[], board: string, results: number[]): Hand {
  return {
    board,
    pot_bb: 40,
    players: results.map((result_bb, index) => ({
      player_id: index + 1,
      pseudo: `Joueur ${index + 1}`,
      seat: index + 1,
      position: "",
      stack_bb: 100,
      cards: null,
      is_hero: index === 0,
      result_bb,
    })),
    actions: moves.map(([street, player_id, type, amount_bb, street_total_bb]) => ({
      street,
      player_id,
      pseudo: `Joueur ${player_id}`,
      type,
      amount_bb,
      street_total_bb,
      all_in: false,
      pot_before_bb: 0,
      to_call_bb: null,
    })),
  } as unknown as Hand;
}

const BLINDS: Move[] = [
  ["preflop", 2, "small_blind", 0.5, 0.5],
  ["preflop", 3, "big_blind", 1, 1],
];

test("chaque action et chaque street ont leur moment", () => {
  const hand = makeHand(
    [
      ...BLINDS,
      ["preflop", 1, "raise", 3, 3],
      ["preflop", 2, "fold", 0, 0.5],
      ["preflop", 3, "call", 2, 3],
      ["flop", 3, "check", 0, 0],
      ["flop", 1, "bet", 4, 4],
      ["flop", 3, "fold", 0, 0],
    ],
    "As 9c 4h",
    [3.5, -0.5, -3],
  );
  const { frames, actionFrames, decisionFrames } = buildReplay(hand);

  // Blindes, trois actions, flop, trois actions, fin.
  assert.equal(frames.length, 9);
  assert.deepEqual(actionFrames, [0, 0, 1, 2, 3, 5, 6, 7]);
  assert.deepEqual([frames[0].pot, frames[0].toAct], [1.5, 1]);
  assert.deepEqual(frames[4].board, ["As", "9c", "4h"]);
  assert.deepEqual([frames[4].pot, frames[4].seats[1].bet, frames[4].seats[1].stack], [6.5, 0, 97]);
  assert.equal(frames[4].seats[2].folded, true);

  // Au moment de décider, l'action du héros n'est pas encore faite.
  assert.deepEqual(decisionFrames, [0, 5]);
  assert.equal(frames[5].toAct, 1);
  assert.deepEqual([frames[6].action?.type, frames[6].pot], ["bet", 10.5]);

  const last = frames.at(-1)!;
  assert.deepEqual([last.end, last.pot, last.seats[1].stack], [true, 40, 103.5]);
});

test("après un tapis, les cartes restantes tombent une street à la fois", () => {
  const hand = makeHand(
    [...BLINDS, ["preflop", 1, "raise", 100, 100], ["preflop", 3, "call", 99, 100]],
    "As 9c 4h 2d Jc",
    [100, -0.5, -100],
  );
  const { frames } = buildReplay(hand);
  assert.deepEqual(
    frames.map((frame) => frame.board.length),
    [0, 0, 0, 3, 4, 5, 5],
  );
});

test("une main sans flop n'a ni board ni street de plus", () => {
  const { frames } = buildReplay(makeHand([...BLINDS, ["preflop", 2, "fold", 0, 0.5]], "", [0, -0.5, 0.5]));
  assert.deepEqual(
    frames.map((frame) => frame.street),
    ["preflop", "preflop", "preflop"],
  );
});
