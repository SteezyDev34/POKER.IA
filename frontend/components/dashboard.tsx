import type { Dashboard as DashboardData, ProfileStat, Stat, StyleRule } from "@/lib/api";
import { count, describeLimits, money, percent, STATS, statSample, statValue, winrate } from "@/lib/format";
import { styleTerm } from "@/lib/glossary";
import { Result } from "./home";
import { TermHelp } from "./term-help";

interface Props {
  data: DashboardData;
  /** Mains comptées : « Sur toutes tes mains ». */
  scope: string;
}

export function Dashboard({ data, scope }: Props) {
  const { profile, bb_per_100, bb_per_100_margin } = data;
  // Tant que la marge dépasse le résultat, on ne sait même pas s'il est gagnant ou perdant.
  const uncertain = bb_per_100_margin === null || bb_per_100_margin >= Math.abs(bb_per_100);
  return (
    <section className="card" aria-label="Tableau de bord">
      <div className="list-header">
        <h2>Mon jeu</h2>
        <span className="muted">{scope}</span>
      </div>
      <div className="dashboard">
        <div className="stack">
          <dl className="kpis main-kpis">
            <div>
              <dt>
                Résultat <TermHelp term="result" />
              </dt>
              <dd>
                <Result value={data.result_bb} />
              </dd>
              <dd className="detail">
                {data.money.map(({ amount, currency }) => money(amount, currency)).join(" · ")}
              </dd>
            </div>
            <div>
              <dt>
                Gain pour 100 mains <TermHelp term="winrate" />
              </dt>
              <dd className={uncertain ? "weak" : undefined}>{winrate(bb_per_100)}</dd>
              <dd className="detail">
                {bb_per_100_margin === null ? (
                  "une seule main"
                ) : (
                  <>
                    à {winrate(bb_per_100_margin, false)} près <TermHelp term="margin" />
                    {uncertain && " : trop tôt pour conclure"}
                  </>
                )}
              </dd>
            </div>
            <div>
              <dt>
                Mains jouées <TermHelp term="sample" />
              </dt>
              <dd>{count(profile.hands, "main")}</dd>
              <dd className="detail">{count(data.sessions, "session")}</dd>
            </div>
          </dl>
          <dl className="kpis">
            {STATS.map(([stat, name, meaning]) => (
              <Kpi key={stat} stat={stat} name={name} meaning={meaning} value={profile.stats[stat]} />
            ))}
          </dl>
          <p className="muted small">
            En gris : trop peu de cas pour s&apos;y fier. Sous chaque valeur, le nombre de fois sur
            le nombre d&apos;occasions.
          </p>
        </div>
        <PlayStyle data={data} />
      </div>
    </section>
  );
}

function Kpi(props: { stat: Stat; name: string; meaning: string; value: ProfileStat }) {
  const { stat, name, meaning, value } = props;
  return (
    <div>
      <dt>
        <b>
          {name} <TermHelp term={stat} />
        </b>{" "}
        {meaning}
      </dt>
      <dd className={value.confidence === "faible" ? "weak" : undefined}>
        {statValue(stat, value.raw)}
      </dd>
      <dd className="detail">{statSample(stat, value)}</dd>
    </div>
  );
}

function PlayStyle({ data }: { data: DashboardData }) {
  const { profile, styles, min_hands } = data;
  const style = styles.find(({ name }) => name === profile.profile);
  const { vpip, pfr } = profile.stats;
  const known = vpip.smoothed !== null && pfr.smoothed !== null;
  return (
    <div className="play-style">
      <h3>
        Mon style de jeu <TermHelp term="play-style" />
      </h3>
      <p className="style-name">
        <strong>{profile.profile}</strong>
        {style && (
          <span className="badge">
            confiance {profile.confidence} <TermHelp term="confidence" />
          </span>
        )}
      </p>
      <p>{style ? style.description : whyUnknown(profile.hands, min_hands, known)}</p>
      {style && (
        <p>
          <b>Face à ce style :</b> {style.advice}
        </p>
      )}
      <table className="styles">
        <thead>
          <tr>
            <th>Style</th>
            <th>VPIP</th>
            <th>PFR</th>
          </tr>
        </thead>
        <tbody>
          {styles.map((item) => (
            <StyleRow key={item.name} style={item} current={item === style} />
          ))}
        </tbody>
        {known && (
          <tfoot>
            <tr>
              <th scope="row">
                Toi, estimé <TermHelp term="estimate" />
              </th>
              <td>{percent(vpip.smoothed!)}</td>
              <td>{percent(pfr.smoothed!)}</td>
            </tr>
          </tfoot>
        )}
      </table>
      {known && (
        <p className="muted small">
          « Estimé » : tes chiffres sont rapprochés de la moyenne de tes adversaires, de moins en
          moins à mesure que tu joues.
        </p>
      )}
    </div>
  );
}

function StyleRow({ style, current }: { style: StyleRule; current: boolean }) {
  const term = styleTerm(style.name);
  return (
    <tr aria-current={current || undefined}>
      <th scope="row">
        {current && "✓ "}
        {style.name} {term && <TermHelp term={term} />}
      </th>
      <td>{describeLimits(style.rules.vpip)}</td>
      <td>{describeLimits(style.rules.pfr)}</td>
    </tr>
  );
}

function whyUnknown(hands: number, minHands: number, known: boolean) {
  if (hands < minHands) {
    return `Il faut au moins ${count(minHands, "main")} pour donner un style : il en manque ${minHands - hands}.`;
  }
  if (!known) return "Pas encore assez de mains de tes adversaires pour te comparer à eux.";
  return "Ton jeu se situe entre plusieurs styles : aucun ne correspond vraiment.";
}
