"use client";

import type { Settings } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { CoachForm } from "./coach-form";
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
            <CoachForm settings={settings} onSaved={reload} />
          </section>
        </>
      )}
    </div>
  );
}
