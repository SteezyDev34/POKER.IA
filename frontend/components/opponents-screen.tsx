"use client";

import type { AverageOpponent, OpponentStat, OpponentsReport, Stat } from "@/lib/api";
import { count, formatRange, STATS, statSample, statValue } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { Notice } from "./notice";
import { TermHelp } from "./term-help";

const LEVELS: Record<OpponentStat["level"], { label: string; tone: string }> = {
  above: { label: "Au-dessus", tone: "debatable" },
  below: { label: "En dessous", tone: "debatable" },
  normal: { label: "Dans le repère", tone: "good" },
  unclear: { label: "Pas encore net", tone: "" },
  too_few: { label: "Trop peu de cas", tone: "" },
};

/** Stats montrées pour chaque habitué : celles qui changent le plus la façon de jouer contre lui. */
const REGULAR_STATS: Stat[] = ["vpip", "pfr", "three_bet", "fold_to_c_bet"];

export function OpponentsScreen() {
  const { data, error } = useApi<OpponentsReport>("/opponents");
  return (
    <div className="stack">
      <h1>Adversaires</h1>
      {error && <Notice tone="error">{error}</Notice>}
      {data?.average.players === 0 && (
        <p className="empty">Aucun adversaire pour l&apos;instant : importe d&apos;abord tes mains.</p>
      )}
      {data && data.average.players > 0 && (
        <>
          <Average average={data.average} />
          <Regulars report={data} />
        </>
      )}
    </div>
  );
}

function Average({ average }: { average: AverageOpponent }) {
  const stats = new Map(average.stats.map((item) => [item.stat, item]));
  const trends = average.stats.filter((item) => item.advice);
  return (
    <section className="card">
      <div className="list-header">
        <h2>
          L&apos;adversaire moyen <TermHelp term="average-opponent" />
        </h2>
        <span className="muted">
          {count(average.players, "joueur")}, {count(average.hands, "main")}
        </span>
      </div>
      <p>
        Tous tes adversaires réunis, comme s&apos;ils n&apos;étaient qu&apos;un seul joueur. À
        utiliser contre un inconnu.
      </p>
      <h3>Comment en profiter</h3>
      {trends.length > 0 ? (
        <ul className="trends">
          {trends.map(({ stat, meaning, advice }) => (
            <li key={stat}>
              <b>{meaning}</b> {advice}
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">
          Aucune tendance assez nette pour l&apos;instant. Les conseils apparaîtront ici avec plus de
          mains.
        </p>
      )}
      <div className="table-scroll">
        <table className="stats">
          <thead>
            <tr>
              <th>Stat</th>
              <th>Moyenne</th>
              <th>
                Fourchette <TermHelp term="likely-range" />
              </th>
              <th>Repère</th>
              <th>Lecture</th>
            </tr>
          </thead>
          <tbody>
            {STATS.map(([stat, name, meaning]) => {
              const item = stats.get(stat);
              if (!item) return null;
              const { label, tone } = LEVELS[item.level];
              return (
                <tr key={stat}>
                  <th scope="row">
                    {name} <TermHelp term={stat} /> <small>{meaning}</small>
                  </th>
                  <td className={item.level === "too_few" ? "weak" : undefined}>
                    {statValue(stat, item.value)} <small>{statSample(stat, item)}</small>
                  </td>
                  <td className="weak span">
                    {item.low === null || item.high === null
                      ? "–"
                      : formatRange(stat, item.low, item.high)}
                  </td>
                  <td className="weak span">{formatRange(stat, item.usual_min, item.usual_max)}</td>
                  <td>
                    <span className={`badge ${tone}`}>{label}</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="muted small">
        Sous chaque moyenne, le nombre de fois sur le nombre d&apos;occasions. Un conseil
        n&apos;apparaît que si toute la fourchette sort du repère.
      </p>
    </section>
  );
}

function Regulars({ report }: { report: OpponentsReport }) {
  const { regulars, regular_hands, most_seen_hands, average } = report;
  const hidden = average.players - regulars.length;
  return (
    <section className="card">
      <div className="list-header">
        <h2>
          Mes habitués <TermHelp term="regular" />
        </h2>
        <span className="muted">à partir de {count(regular_hands, "main")} avec toi</span>
      </div>
      {regulars.length === 0 ? (
        <p>
          Personne pour l&apos;instant : ton adversaire le plus croisé a joué{" "}
          {count(most_seen_hands, "main")} avec toi, et il en faut {regular_hands} pour commencer à se
          fier à ses chiffres.
        </p>
      ) : (
        <>
          <div className="table-scroll">
            <table className="stats">
              <thead>
                <tr>
                  <th>Joueur</th>
                  <th>Mains</th>
                  {REGULAR_STATS.map((stat) => (
                    <th key={stat}>
                      {STATS.find(([id]) => id === stat)?.[1]} <TermHelp term={stat} />
                    </th>
                  ))}
                  <th>
                    Style <TermHelp term="play-style" />
                  </th>
                </tr>
              </thead>
              <tbody>
                {regulars.map((player) => (
                  <tr key={player.player_id}>
                    <th scope="row">{player.pseudo}</th>
                    <td>{player.hands}</td>
                    {REGULAR_STATS.map((stat) => {
                      const value = player.stats[stat];
                      return (
                        <td key={stat} className={value.confidence === "faible" ? "weak" : undefined}>
                          {statValue(stat, value.raw)} <small>{statSample(stat, value)}</small>
                        </td>
                      );
                    })}
                    <td>
                      {player.profile}
                      {player.advice && (
                        <small>
                          {player.advice} Confiance {player.confidence}.
                        </small>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted small">En gris : trop peu de cas pour s&apos;y fier.</p>
        </>
      )}
      {regulars.length > 0 && hidden > 0 && (
        <p className="muted small">
          {count(hidden, "autre")} {hidden > 1 ? "joueurs croisés" : "joueur croisé"} trop peu
          souvent.
        </p>
      )}
    </section>
  );
}
