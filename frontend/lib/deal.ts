/** Cases à remplir : tes deux cartes, le flop, la turn, la river. Une case vide est tirée au hasard. */
export type Slots = (string | null)[];

export const SLOT_GROUPS = [
  { name: "Ta main", slots: [0, 1] },
  { name: "Flop", slots: [2, 3, 4] },
  { name: "Turn", slots: [5] },
  { name: "River", slots: [6] },
];

export const NO_CARDS: Slots = Array(7).fill(null);

interface Picking {
  slots: Slots;
  /** Case qui recevra la prochaine carte. */
  active: number;
}

/** Pose la carte dans la case active et passe à la prochaine vide, ou retire une carte déjà posée. */
export function pickCard({ slots, active }: Picking, card: string): Picking {
  const taken = slots.indexOf(card);
  if (taken >= 0) return { slots: slots.with(taken, null), active: taken };
  const filled = slots.with(active, card);
  const after = filled.indexOf(null, active);
  const next = after >= 0 ? after : filled.indexOf(null);
  return { slots: filled, active: next >= 0 ? next : active };
}

/** Ce que l'API attend. Ce qui est absent est laissé au hasard. */
export function dealOf(slots: Slots): { cards?: string; board?: Slots } {
  const cards = slots.slice(0, 2).filter((card) => card !== null);
  const board = slots.slice(2);
  return {
    ...(cards.length > 0 && { cards: cards.join(" ") }),
    ...(board.some((card) => card !== null) && { board }),
  };
}
