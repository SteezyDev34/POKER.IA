"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { messageOf, post, upload, type ImportResult, type Settings } from "@/lib/api";
import { count } from "@/lib/format";
import { Notice } from "./notice";

interface Props {
  settings: Settings;
  onImported: () => void;
}

export function ImportPanel({ settings, onImported }: Props) {
  const picker = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<ImportResult>();
  const [error, setError] = useState<string>();

  async function run(action: () => Promise<ImportResult>) {
    setBusy(true);
    setReport(undefined);
    setError(undefined);
    try {
      setReport(await action());
      onImported();
    } catch (failure) {
      setError(messageOf(failure));
    }
    setBusy(false);
  }

  return (
    <section className="card import">
      <div className="actions">
        <button
          type="button"
          className="primary"
          disabled={busy || !settings.folder_ok}
          onClick={() => run(() => post("/imports/scan"))}
        >
          {busy ? "Import en cours…" : "Importer les nouvelles mains"}
        </button>
        <button type="button" disabled={busy} onClick={() => picker.current?.click()}>
          Ajouter des fichiers…
        </button>
        <input
          ref={picker}
          type="file"
          accept=".txt"
          multiple
          hidden
          onChange={(event) => {
            const { files } = event.target;
            if (files?.length) {
              run(() => upload<ImportResult>("/imports", files)).then(() => {
                // Permet de choisir de nouveau le même fichier.
                if (picker.current) picker.current.value = "";
              });
            }
          }}
        />
      </div>
      {!settings.folder_ok && (
        <Notice tone="error">
          {settings.message} <Link href="/reglages">Changer l&apos;emplacement</Link>
        </Notice>
      )}
      {error && (
        <Notice tone="error">
          {error} <Link href="/reglages">Voir les réglages</Link>
        </Notice>
      )}
      {report && <Report report={report} />}
    </section>
  );
}

function Report({ report }: { report: ImportResult }) {
  const skipped = Object.entries(report.skipped);
  const problems = [
    ...report.failed.map(({ file, hand_number, reason }) =>
      [file, hand_number && `main ${hand_number}`, reason].filter(Boolean).join(" : "),
    ),
    ...report.unreadable_files.map(({ file, reason }) => `${file} : ${reason}`),
  ];
  return (
    <Notice tone="ok">
      <strong>
        {report.added === 0 ? "Aucune nouvelle main" : `${count(report.added, "main")} en plus`}
      </strong>
      {report.duplicates > 0 && `, ${count(report.duplicates, "main")} déjà connue${report.duplicates > 1 ? "s" : ""}`}
      .
      {report.waiting && report.waiting.length > 0 && (
        <p>
          {count(report.waiting.length, "fichier")} en attente, car modifié
          {report.waiting.length > 1 ? "s" : ""} il y a peu : la session est peut-être encore en
          cours. Relance l&apos;import plus tard.
        </p>
      )}
      {skipped.map(([reason, total]) => (
        <p key={reason}>
          {count(total, "main")} hors cash game Hold&apos;em : {reason}
        </p>
      ))}
      <Details title="Mains ou fichiers refusés" lines={problems} />
      <Details title="Mains absentes de l'historique" lines={report.gaps} />
    </Notice>
  );
}

function Details({ title, lines }: { title: string; lines: string[] }) {
  if (lines.length === 0) return null;
  return (
    <details>
      <summary>
        {title} ({lines.length})
      </summary>
      <ul>
        {lines.map((line, index) => (
          <li key={index}>{line}</li>
        ))}
      </ul>
    </details>
  );
}
