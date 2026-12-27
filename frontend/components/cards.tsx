const SUITS: Record<string, [string, string]> = {
  s: ["♠", "pique"],
  h: ["♥", "cœur"],
  d: ["♦", "carreau"],
  c: ["♣", "trèfle"],
};
const RANKS: Record<string, string> = { T: "10", J: "V", Q: "D", K: "R", A: "A" };

export function Card({ card }: { card: string }) {
  const [rank, suit] = card;
  const [symbol, name] = SUITS[suit] ?? ["", ""];
  return (
    <span className={`playing-card suit-${suit}`} role="img" aria-label={`${RANKS[rank] ?? rank} de ${name}`}>
      <span>{rank === "T" ? "10" : rank}</span>
      <span>{symbol}</span>
    </span>
  );
}

/** Cartes écrites « Ah Kd ». */
export function Cards({ cards }: { cards: string }) {
  return (
    <span className="cards">
      {cards.split(" ").map((card) => (
        <Card key={card} card={card} />
      ))}
    </span>
  );
}

export function HiddenCards() {
  return (
    <span className="cards" role="img" aria-label="Cartes cachées">
      <span className="playing-card back" />
      <span className="playing-card back" />
    </span>
  );
}
