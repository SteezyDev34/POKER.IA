import type { Action, ProfileStat, Stat, Street, StyleLimits, Verdict } from "./api";

const number = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });
const precise = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 });
const signed = new Intl.NumberFormat("fr-FR", {
  maximumFractionDigits: 1,
  signDisplay: "exceptZero",
});
const signedWhole = new Intl.NumberFormat("fr-FR", {
  maximumFractionDigits: 0,
  signDisplay: "exceptZero",
});
const dateTime = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" });
const time = new Intl.DateTimeFormat("fr-FR", { timeStyle: "short" });

// Sous 10 bb, un dixième est trop grossier : une petite blinde peut valoir 0,25 bb.
export const bb = (value: number) =>
  `${(Math.abs(value) < 10 ? precise : number).format(value)} bb`;
export const signedBb = (value: number) => `${signed.format(value)} bb`;
/** Gain pour 100 mains. Il se compte en dizaines de bb : pas de décimale. */
export const winrate = (value: number, withSign = true) =>
  `${withSign ? signedWhole.format(value) : Math.round(value)} bb`;
export const money = (value: number, currency: string) =>
  new Intl.NumberFormat("fr-FR", { style: "currency", currency, signDisplay: "exceptZero" }).format(
    value,
  );
export const percent = (value: number) => `${number.format(value)} %`;
export const points = (value: number) => `${signed.format(value)} pts`;
export const formatDate = (iso: string) => dateTime.format(new Date(iso));
export const formatTime = (iso: string) => time.format(new Date(iso));
export const count = (value: number, word: string) =>
  `${number.format(value)} ${word}${Math.abs(value) >= 2 ? "s" : ""}`;

export const STREET_NAMES: Record<Street, string> = {
  preflop: "Préflop",
  flop: "Flop",
  turn: "Turn",
  river: "River",
};

/** « relance à 3 bb », à la troisième personne. */
export function describeAction(
  action: Pick<Action, "type" | "amount_bb" | "street_total_bb" | "all_in">,
  amount = bb,
) {
  const words: Record<Action["type"], string> = {
    ante: `ante ${amount(action.amount_bb)}`,
    small_blind: `petite blinde ${amount(action.amount_bb)}`,
    big_blind: `grosse blinde ${amount(action.amount_bb)}`,
    extra_blind: `blinde ${amount(action.amount_bb)}`,
    fold: "se couche",
    check: "checke",
    call: `paie ${amount(action.amount_bb)}`,
    bet: `mise ${amount(action.street_total_bb)}`,
    raise: `relance à ${amount(action.street_total_bb)}`,
  };
  return words[action.type] + (action.all_in ? " (tapis)" : "");
}

/** « Relancer à 3 bb » : un choix, joué ou conseillé. */
export function describeMove(type: Action["type"], total: number | null, amount = bb) {
  const size = total === null ? "" : ` ${amount(total)}`;
  const words: Partial<Record<Action["type"], string>> = {
    fold: "Se coucher",
    check: "Checker",
    call: "Payer",
    bet: `Miser${size}`,
    raise: `Relancer à${size}`,
  };
  return words[type] ?? type;
}

export const VERDICTS: Record<Verdict, { label: string; mark: string; tone: string }> = {
  bonne: { label: "Bonne décision", mark: "✓", tone: "good" },
  discutable: { label: "Discutable", mark: "~", tone: "debatable" },
  erreur: { label: "Erreur", mark: "✕", tone: "mistake" },
};

export const STATS: [Stat, string, string][] = [
  ["vpip", "VPIP", "mains jouées"],
  ["pfr", "PFR", "relance préflop"],
  ["three_bet", "3-bet", "surrelance préflop"],
  ["fold_to_three_bet", "Fold to 3-bet", "se couche face à une surrelance"],
  ["c_bet", "C-bet", "mise au flop après avoir relancé"],
  ["fold_to_c_bet", "Fold to c-bet", "se couche face à cette mise"],
  ["aggression", "AF", "mises et relances par suivi"],
  ["wtsd", "WTSD", "va à l'abattage"],
];

export function statValue(stat: Stat, value: number | null) {
  if (value === null) return "–";
  return stat === "aggression" ? number.format(value) : `${Math.round(value)} %`;
}

/** « 20 à 28 % », ou « 2 à 3,5 » pour l'agressivité, qui est un rapport. */
export const formatRange = (stat: Stat, low: number, high: number) =>
  stat === "aggression"
    ? `${number.format(low)} à ${number.format(high)}`
    : `${Math.round(low)} à ${Math.round(high)} %`;

/** « 18 à 25 % », « moins de 15 % » : ce qu'un style demande pour une stat en %. */
export function describeLimits(limits?: StyleLimits) {
  if (!limits) return "–";
  const low = limits.min ?? limits.above;
  const high = limits.max ?? limits.below;
  if (low != null && high != null) return `${low} à ${high} %`;
  if (low != null) return `${limits.min != null ? "au moins" : "plus de"} ${low} %`;
  return `${limits.max != null ? "au plus" : "moins de"} ${high} %`;
}

/** Nombre de cas derrière la stat, seul moyen de savoir ce qu'elle vaut. */
export const statSample = (stat: Stat, { made, chances }: Pick<ProfileStat, "made" | "chances">) =>
  stat === "aggression" ? `${made} / ${chances} suivis` : `${made} / ${chances}`;

export const TOOL_STEPS: Record<string, string> = {
  get_hand: "Relit la main",
  calc_equity: "Calcule l'equity",
  pot_odds: "Calcule la cote du pot",
  get_range: "Cherche une range de référence",
  get_player_profile: "Regarde le profil du joueur",
  get_average_opponent: "Regarde le profil moyen de tes adversaires",
  get_session_profile: "Compare sa session à ses habitudes",
  get_session_hands: "Relit ses mains précédentes",
  search_knowledge: "Cherche dans les formations",
};
