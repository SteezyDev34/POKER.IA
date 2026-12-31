"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import type { Dashboard as DashboardData, HandPage, Settings } from "@/lib/api";
import { bb, count, formatDate } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { Cards } from "./cards";
import { Dashboard } from "./dashboard";
import { FolderForm } from "./folder-form";
import { ImportPanel } from "./import-panel";
import { useMoney } from "./money";
import { Notice } from "./notice";

const PAGE_SIZE = 50;
const POSITIONS = ["UTG", "UTG+1", "UTG+2", "UTG+3", "LJ", "HJ", "CO", "BTN", "SB", "BB"];

export function Home() {
  const { data: settings, error, reload } = useApi<Settings>("/settings");
  if (error && !settings) return <Notice tone="error">{error}</Notice>;
  if (!settings) return null;
  if (!settings.history_folder) return <FirstLaunch settings={settings} onSaved={reload} />;
  return <HandList settings={settings} />;
}

function FirstLaunch({ settings, onSaved }: { settings: Settings; onSaved: () => void }) {
  return (
    <div className="narrow stack">
      <h1>Où sont tes historiques ?</h1>
      <p>
        POKER.IA lit les fichiers que Winamax enregistre sur ton ordinateur, sans jamais les
        modifier. Ce dossier pourra être changé à tout moment dans les réglages.
      </p>
      <section className="card">
        <FolderForm settings={settings} onSaved={onSaved} />
      </section>
    </div>
  );
}

function HandList({ settings }: { settings: Settings }) {
  const router = useRouter();
  const params = useSearchParams();
  const filters = new URLSearchParams(params);
  filters.delete("page");
  const filtered = filters.size > 0;
  const page = Math.max(1, Number.parseInt(params.get("page") ?? "1", 10) || 1);

  const query = new URLSearchParams(filters);
  query.set("page", String(page));
  query.set("page_size", String(PAGE_SIZE));
  const { data, error, loading, reload } = useApi<HandPage>(`/hands?${query}`);

  // Trier par position ou par résultat fausserait les stats : seuls la période et la session comptent.
  const played = new URLSearchParams(filters);
  played.delete("position");
  played.delete("result");
  const dashboard = useApi<DashboardData | null>(`/hero/dashboard?${played}`);
  const scope =
    (played.size === 0
      ? "Sur toutes tes mains"
      : played.has("session_id")
        ? "Sur la session choisie"
        : "Sur la période choisie") +
    (played.size < filters.size ? ", sans tenir compte de la position ni du résultat" : "");

  function reloadAll() {
    reload();
    dashboard.reload();
  }

  function change(name: string, value: string) {
    const next = new URLSearchParams(filters);
    if (value) next.set(name, value);
    else next.delete(name);
    router.replace(`/?${next}`, { scroll: false });
  }
  function pageLink(target: number) {
    const next = new URLSearchParams(filters);
    next.set("page", String(target));
    return `/?${next}`;
  }

  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  return (
    <div className="stack">
      <ImportPanel settings={settings} onImported={reloadAll} />
      {dashboard.error && <Notice tone="error">{dashboard.error}</Notice>}
      {dashboard.data && <Dashboard data={dashboard.data} scope={scope} />}

      <section className="card">
        <div className="list-header">
          <h1>Mes mains</h1>
          {data && <span className="muted">{count(data.total, "main")}</span>}
        </div>
        <div className="filters">
          <label>
            Position
            <select
              value={params.get("position") ?? ""}
              onChange={(event) => change("position", event.target.value)}
            >
              <option value="">Toutes</option>
              {POSITIONS.map((position) => (
                <option key={position}>{position}</option>
              ))}
            </select>
          </label>
          <label>
            Résultat
            <select
              value={params.get("result") ?? ""}
              onChange={(event) => change("result", event.target.value)}
            >
              <option value="">Tous</option>
              <option value="won">Gagnées</option>
              <option value="lost">Perdues</option>
              <option value="even">Sans gain ni perte</option>
            </select>
          </label>
          <label>
            Du
            <input
              type="date"
              value={params.get("first_day") ?? ""}
              onChange={(event) => change("first_day", event.target.value)}
            />
          </label>
          <label>
            Au
            <input
              type="date"
              value={params.get("last_day") ?? ""}
              onChange={(event) => change("last_day", event.target.value)}
            />
          </label>
          {params.has("session_id") && (
            <button type="button" onClick={() => change("session_id", "")}>
              Une seule session ✕
            </button>
          )}
          {filtered && (
            <Link href="/" replace scroll={false}>
              Tout afficher
            </Link>
          )}
        </div>

        {error && <Notice tone="error">{error}</Notice>}
        {data?.hands.length === 0 && (
          <p className="empty">
            {filtered
              ? "Aucune main ne correspond à ces filtres."
              : "Aucune main pour l'instant : importe tes historiques avec le bouton ci-dessus."}
          </p>
        )}
        {data && data.hands.length > 0 && (
          <div className="table-scroll" aria-busy={loading}>
            <table className="hands">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Table</th>
                  <th>Position</th>
                  <th>Cartes</th>
                  <th>Board</th>
                  <th className="number">Pot</th>
                  <th className="number">Résultat</th>
                </tr>
              </thead>
              <tbody>
                {data.hands.map((hand) => (
                  <tr key={hand.id}>
                    <td>
                      <Link href={`/mains/${hand.id}`} className="row-link">
                        {formatDate(hand.date)}
                      </Link>
                    </td>
                    <td>
                      {hand.table_name} <span className="muted">{hand.stakes}</span>
                    </td>
                    <td>{hand.position ?? "–"}</td>
                    <td>{hand.cards ? <Cards cards={hand.cards} /> : "–"}</td>
                    <td>{hand.board ? <Cards cards={hand.board} /> : "–"}</td>
                    <td className="number">{bb(hand.pot_bb)}</td>
                    <td className="number">
                      <Result value={hand.result_bb} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pages > 1 && (
          <nav className="pages" aria-label="Pages">
            {page > 1 ? <Link href={pageLink(page - 1)}>← Plus récentes</Link> : <span />}
            <span className="muted">
              Page {page} sur {pages}
            </span>
            {page < pages ? <Link href={pageLink(page + 1)}>Plus anciennes →</Link> : <span />}
          </nav>
        )}
      </section>
    </div>
  );
}

export function Result({ value }: { value: number | null }) {
  const { signed } = useMoney();
  if (value === null) return "–";
  const tone = value > 0 ? "won" : value < 0 ? "lost" : "muted";
  return <span className={tone}>{signed(value)}</span>;
}
