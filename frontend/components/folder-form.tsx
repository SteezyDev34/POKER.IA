"use client";

import { useState, type FormEvent } from "react";
import { messageOf, post, type FolderCheck, type Settings } from "@/lib/api";
import { Notice } from "./notice";

interface Props {
  settings: Settings;
  onSaved: () => void;
}

export function FolderForm({ settings, onSaved }: Props) {
  const [folder, setFolder] = useState(settings.history_folder ?? "");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<FolderCheck>();

  function change(value: string) {
    setFolder(value);
    setResult(undefined);
  }

  async function run(action: () => Promise<FolderCheck>) {
    setBusy(true);
    setResult(undefined);
    try {
      setResult(await action());
    } catch (error) {
      setResult({ ok: false, message: messageOf(error) });
    }
    setBusy(false);
  }

  const test = () =>
    run(async () => {
      const check = await post<FolderCheck>("/settings/test", { history_folder: folder });
      return check.ok ? { ok: true, message: `${check.message}. Le dossier convient.` } : check;
    });

  function save(event: FormEvent) {
    event.preventDefault();
    run(async () => {
      const saved = await post<Settings>("/settings", { history_folder: folder }, "PUT");
      setFolder(saved.history_folder ?? "");
      onSaved();
      return { ok: true, message: `Dossier enregistré : ${saved.message}.` };
    });
  }

  const others = settings.suggestions.filter((suggestion) => suggestion !== folder);
  const empty = !folder.trim();
  return (
    <form onSubmit={save} className="folder-form">
      <label htmlFor="folder">Dossier des historiques Winamax</label>
      <input
        id="folder"
        type="text"
        value={folder}
        onChange={(event) => change(event.target.value)}
        placeholder="~/Documents/winamax/accounts/COMPTE/history"
        spellCheck={false}
        autoCapitalize="off"
        autoComplete="off"
        aria-describedby="folder-help"
      />
      <p id="folder-help" className="muted">
        Colle le chemin complet du dossier. Sur Mac : dans le Finder, clic droit sur le dossier,
        maintenir la touche Option, puis « Copier … en tant que nom de chemin ».
      </p>
      {others.length > 0 && (
        <div className="suggestions">
          <span>Trouvé sur cet ordinateur :</span>
          {others.map((suggestion) => (
            <button key={suggestion} type="button" className="link" onClick={() => change(suggestion)}>
              {suggestion}
            </button>
          ))}
        </div>
      )}
      <div className="actions">
        <button type="button" onClick={test} disabled={busy || empty}>
          Tester
        </button>
        <button type="submit" className="primary" disabled={busy || empty}>
          Enregistrer
        </button>
      </div>
      {result && <Notice tone={result.ok ? "ok" : "error"}>{result.message}</Notice>}
    </form>
  );
}
