import assert from "node:assert/strict";
import { test } from "node:test";
import { combos, GRID } from "./ranges.ts";

test("la grille contient chaque main une fois, à sa place", () => {
  const hands = GRID.flat();
  assert.equal(new Set(hands).size, 169);
  assert.equal(combos(hands), 1326);
  assert.equal(GRID[0][0], "AA");
  assert.equal(GRID[0][1], "AKs");
  assert.equal(GRID[1][0], "AKo");
  assert.equal(GRID[12][12], "22");
});
