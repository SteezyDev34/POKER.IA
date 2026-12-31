import assert from "node:assert/strict";
import { test } from "node:test";
import { describeLimits } from "./format.ts";

test("les limites d'un style se lisent en toutes lettres", () => {
  assert.equal(describeLimits({ min: 18, max: 25 }), "18 à 25 %");
  assert.equal(describeLimits({ below: 15 }), "moins de 15 %");
  assert.equal(describeLimits({ above: 40, max: null }), "plus de 40 %");
  assert.equal(describeLimits(undefined), "–");
});
