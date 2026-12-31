import assert from "node:assert/strict";
import { test } from "node:test";
import { dealOf, NO_CARDS, pickCard } from "./deal.ts";

test("les cartes remplissent les cases dans l'ordre et se retirent d'un clic", () => {
  let state = { slots: NO_CARDS, active: 0 };
  for (const card of ["As", "Ks", "9c"]) state = pickCard(state, card);
  assert.deepEqual(state, { slots: ["As", "Ks", "9c", null, null, null, null], active: 3 });
  state = pickCard(state, "Ks");
  assert.deepEqual(state, { slots: ["As", null, "9c", null, null, null, null], active: 1 });
  // La case suivante est la prochaine vide, pas la voisine déjà remplie.
  assert.equal(pickCard(state, "Qs").active, 3);
  // Depuis la river, revenir à la première case vide.
  assert.equal(pickCard({ ...state, active: 6 }, "2d").active, 1);
});

test("les cases vides sont laissées au hasard", () => {
  assert.deepEqual(dealOf(NO_CARDS), {});
  assert.deepEqual(dealOf(["As", null, null, null, null, "2d", null]), {
    cards: "As",
    board: [null, null, null, "2d", null],
  });
});
