import { bb, signedBb } from "./format.ts";

export type Unit = "bb" | "currency";

/** Montre les montants, toujours enregistrés en big blinds, dans l'unité choisie. */
export interface Money {
  unit: Unit;
  /** « bb », ou le symbole de la devise. */
  symbol: string;
  amount: (value: number) => string;
  signed: (value: number) => string;
  /** Convertit les montants en bb écrits dans une phrase. */
  text: (sentence: string) => string;
  /** Montant tapé, ramené en big blinds et calé sur les limites permises. */
  toBb: (typed: number, min: number, max: number) => number;
}

export const inBb: Money = {
  unit: "bb",
  symbol: "bb",
  amount: bb,
  signed: signedBb,
  text: (sentence) => sentence,
  toBb: (typed) => typed,
};

const NUMBER = String.raw`\d+(?:[.,]\d+)?`;
// « 22 bb », « 3 à 4 bb », « entre 3 et 4 bb ». « 5 bb/100 » est un taux de gain : il reste en bb.
const AMOUNTS = new RegExp(
  String.raw`(?<![\w.,/])((?:${NUMBER}\s*(?:à|et|ou|-|–)\s*)*${NUMBER})\s*(?:bb|big blinds?)(?![\w/])`,
  "g",
);

export function inCurrency(bigBlind: number, currency: string): Money {
  const format = new Intl.NumberFormat("fr-FR", {
    style: "currency",
    currency,
    currencyDisplay: "narrowSymbol",
  });
  const signed = new Intl.NumberFormat("fr-FR", {
    style: "currency",
    currency,
    currencyDisplay: "narrowSymbol",
    signDisplay: "exceptZero",
  });
  const symbol = format.formatToParts(0).find((part) => part.type === "currency")!.value;
  const amount = (value: number) => format.format(value * bigBlind);
  return {
    unit: "currency",
    symbol,
    amount,
    signed: (value) => signed.format(value * bigBlind),
    text: (sentence) =>
      sentence.replace(AMOUNTS, (_, values: string) =>
        values.replace(new RegExp(NUMBER, "g"), (value) => amount(Number(value.replace(",", ".")))),
      ),
    toBb(typed, min, max) {
      // Une limite s'affiche au centime près : la taper telle qu'on la lit doit suffire.
      const limit = [max, min].find((value) => format.format(typed) === amount(value));
      return limit ?? Number((typed / bigBlind).toFixed(4));
    },
  };
}
