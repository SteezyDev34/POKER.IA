"use client";

import type { Settings } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { FolderForm } from "./folder-form";
import { Notice } from "./notice";

export function SettingsScreen() {
  const { data: settings, error, reload } = useApi<Settings>("/settings");
  return (
    <div className="narrow stack">
      <h1>Réglages</h1>
      {error && <Notice tone="error">{error}</Notice>}
      {settings && (
        <>
          <section className="card">
            {settings.history_folder && !settings.folder_ok && (
              <Notice tone="error">{settings.message}</Notice>
            )}
            <FolderForm settings={settings} onSaved={reload} />
          </section>
          <section className="card">
            <h2>Coach IA</h2>
            {settings.coach_ready ? (
              <p>Une clé API est renseignée : le coach peut répondre.</p>
            ) : (
              <CoachKeyHelp />
            )}
          </section>
        </>
      )}
    </div>
  );
}

export function CoachKeyHelp() {
  return (
    <p>
      Le coach attend une clé API Claude, payante à l&apos;usage. Elle se crée sur{" "}
      <a href="https://platform.claude.com/settings/keys" target="_blank" rel="noreferrer">
        platform.claude.com
      </a>
      , se colle dans le fichier <code>.env</code> à la ligne <code>ANTHROPIC_API_KEY</code>, puis il
      faut relancer POKER.IA. Tout le reste fonctionne sans elle.
    </p>
  );
}
