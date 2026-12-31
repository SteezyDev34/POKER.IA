import assert from "node:assert/strict";
import { test } from "node:test";
import { inBb, inCurrency } from "./money.ts";

const plain = (text: string) => text.replace(/\s/g, " ");
const euros = inCurrency(0.02, "EUR");

test("un montant en bb s'affiche en euros", () => {
  assert.equal(euros.symbol, "€");
  assert.equal(plain(euros.amount(97.5)), "1,95 €");
  assert.equal(plain(euros.signed(-3)), "-0,06 €");
  assert.equal(plain(inBb.amount(97.5)), "97,5 bb");
});

test("les montants écrits par le coach sont convertis, pas le reste", () => {
  const text = (sentence: string) => plain(euros.text(sentence));
  assert.equal(text("Relance à 7,5 bb dans un pot de 10bb."), "Relance à 0,15 € dans un pot de 0,20 €.");
  assert.equal(text("entre 3 et 4.5 bb, ou 2-3 bb"), "entre 0,06 € et 0,09 €, ou 0,04 €-0,06 €");
  const same = "Son 3-bet de 9 % avec A9, 5 bb/100, 1/2 bb, la BB a 77.";
  assert.equal(text(same), same);
  assert.equal(inBb.text("22 bb"), "22 bb");
});

test("un montant tapé en euros revient en bb, limites comprises", () => {
  assert.equal(euros.toBb(0.15, 2, 100), 7.5);
  // Tapis de 1,948 €, affiché 1,95 €.
  assert.equal(euros.toBb(1.95, 2, 97.4), 97.4);
  assert.equal(inBb.toBb(7.5, 2, 100), 7.5);
});
