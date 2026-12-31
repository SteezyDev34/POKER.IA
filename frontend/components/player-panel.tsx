import Link from "next/link";
import type { Hand, ProfileStat, SessionHand, Stat, TablePlayer } from "@/lib/api";
import {
  count,
  describeAction,
  formatTime,
  STATS,
  statSample,
  statValue,
  STREET_NAMES,
} from "@/lib/format";
import type { Money } from "@/lib/money";
import { Cards } from "./cards";
import { Result } from "./home";
import { useMoney } from "./money";
import { Notice } from "./notice";
import { TermHelp } from "./term-help";

interface Props {
  hand: Pick<Hand, "players">;
  players?: TablePlayer[];
  error?: string;
  selectedId: number;
  onSelect: (playerId: number) => void;
  allHands: boolean;
  onAllHands: (value: boolean) => void;
}

export function PlayerPanel(props: Props) {
  const { hand, players, error, selectedId, onSelect, allHands, onAllHands } = props;
  const player = players?.find((item) => item.player_id === selectedId);
  return (
    <section className="card">
      <div className="panel-header">
        <h2>Joueurs</h2>
        <label className="inline">
          <input
            type="checkbox"
            checked={allHands}
            onChange={(event) => onAllHands(event.target.checked)}
          />
          Compter aussi cette main et les suivantes
        </label>
      </div>
      <div className="tabs">
        {hand.players.map(({ player_id, pseudo, position, is_hero }) => {
          const profile = players?.find((item) => item.player_id === player_id);
          return (
            <button
              key={player_id}
              type="button"
              aria-pressed={player_id === selectedId}
              onClick={() => onSelect(player_id)}
            >
              <b>{is_hero ? "Toi" : pseudo}</b>
              <span>
                {position} · {count(profile?.general?.hands ?? 0, "main")}
                {profile?.session && profile.session.gaps.length > 0 && " · ⚠ écart"}
              </span>
            </button>
          );
        })}
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {player && <Profile player={player} allHands={allHands} />}
    </section>
  );
}

function Profile({ player, allHands }: { player: TablePlayer; allHands: boolean }) {
  const { general, session } = player;
  if (!general) return <p className="empty">Première main connue de ce joueur : aucun profil.</p>;
  const gaps = new Map(session?.gaps.map((gap) => [gap.stat, gap]));
  return (
    <>
      <p>
        <strong>{general.profile}</strong>
        {general.profile !== "Indéterminé" && ` (confiance ${general.confidence})`}, sur{" "}
        {count(general.hands, "main")}
        {allHands ? " au total" : " avant celle-ci"}.
        {general.advice && ` ${general.advice}`}
      </p>
      {session && (
        <p className={gaps.size > 0 ? "gap-summary" : "muted"}>
          {gaps.size > 0 && "⚠ "}
          {session.summary}
        </p>
      )}
      <table className="stats">
        <thead>
          <tr>
            <th>Stat</th>
            <th>
              En général <small>{count(general.hands, "main")}</small>
            </th>
            <th>
              Cette session <small>{count(session?.session_hands ?? 0, "main")}</small>
            </th>
          </tr>
        </thead>
        <tbody>
          {STATS.map(([stat, name, meaning]) => {
            const gap = gaps.get(stat);
            return (
              <tr key={stat} className={gap && "gap"}>
                <th scope="row">
                  {name} <TermHelp term={stat} /> <small>{meaning}</small>
                </th>
                <StatCell stat={stat} value={general.stats[stat]} />
                <StatCell
                  stat={stat}
                  value={session?.session_stats[stat]}
                  note={gap && `d'habitude ${statValue(stat, gap.usual)}`}
                />
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="muted small">
        En gris : trop peu de cas pour s&apos;y fier. Sous chaque valeur, le nombre de fois sur le
        nombre d&apos;occasions.
      </p>
      <PreviousHands total={player.previous_total} hands={player.previous_hands} />
    </>
  );
}

function StatCell({ stat, value, note }: { stat: Stat; value?: ProfileStat; note?: string }) {
  if (!value) return <td className="weak">–</td>;
  return (
    <td className={value.confidence === "faible" && !note ? "weak" : undefined}>
      {statValue(stat, value.raw)} <small>{statSample(stat, value)}</small>
      {note && <small className="gap-note">{note}</small>}
    </td>
  );
}

function PreviousHands({ total, hands }: { total: number; hands: SessionHand[] }) {
  const { amount } = useMoney();
  if (hands.length === 0) {
    return <p className="muted">Aucune main précédente à cette table pendant la session.</p>;
  }
  return (
    <details className="previous-hands" open>
      <summary>
        Ses mains précédentes à la table ({hands.length < total ? `${hands.length} sur ${total}` : total})
      </summary>
      <ul>
        {hands.map((hand) => (
          <li key={hand.hand_id}>
            <Link href={`/mains/${hand.hand_id}`}>{formatTime(hand.date)}</Link>
            <span>{hand.position}</span>
            {hand.cards && <Cards cards={hand.cards} />}
            <span className="moves">{describeMoves(hand, amount)}</span>
            <Result value={hand.result_bb} />
          </li>
        ))}
      </ul>
    </details>
  );
}

/** « Préflop : relance à 3 bb, paie 6 bb · Flop : checke » */
function describeMoves(hand: SessionHand, amount: Money["amount"]) {
  const streets = [...new Set(hand.decisions.map((action) => action.street))];
  if (streets.length === 0) return "n'a rien eu à décider";
  return streets
    .map((street) => {
      const moves = hand.decisions.filter((action) => action.street === street);
      return `${STREET_NAMES[street]} : ${moves.map((move) => describeAction(move, amount)).join(", ")}`;
    })
    .join(" · ");
}
