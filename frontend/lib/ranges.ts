import type { RangeChart, RangePosition } from "./api";

const RANKS = [..."AKQJT98765432"];

/** Les 169 mains de départ : paires en diagonale, assorties au-dessus, dépareillées en dessous. */
export const GRID = RANKS.map((row, y) =>
  RANKS.map((column, x) => {
    if (x === y) return row + column;
    return x > y ? `${row}${column}s` : `${column}${row}o`;
  }),
);

/** Façons de recevoir ces mains : 6 pour une paire, 4 si assorties, 12 sinon. */
export const combos = (hands: string[]) =>
  hands.reduce((total, hand) => total + (hand.length === 2 ? 6 : hand[2] === "s" ? 4 : 12), 0);

/** Regroupe les actions d'une même situation, dans l'ordre du fichier. */
export function spotsOf(charts: RangeChart[], position: RangePosition) {
  const spots = new Map<RangePosition | null, RangeChart[]>();
  for (const chart of charts) {
    if (chart.position !== position) continue;
    spots.set(chart.versus, [...(spots.get(chart.versus) ?? []), chart]);
  }
  return [...spots].map(([versus, actions]) => ({ versus, actions }));
}
