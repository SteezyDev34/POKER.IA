"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { messageOf, post, remove, type Exercise, type Simulation } from "@/lib/api";
import { count } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { Notice } from "./notice";

/** Exercices préparés. Leurs cartes ne sont pas montrées : des élèves peuvent regarder l'écran. */
export function ExerciseList() {
  const router = useRouter();
  const { data, error, reload } = useApi<Exercise[]>("/exercises");
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState<number>();
  const [failure, setFailure] = useState<string>();

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setFailure(undefined);
    try {
      await work();
    } catch (caught) {
      setFailure(messageOf(caught));
    }
    setBusy(false);
  }
  const launch = (id: number) =>
    run(async () => {
      const simulation = await post<Simulation>(`/exercises/${id}/simulations`);
      router.push(`/simulateur/${simulation.id}`);
    });
  const erase = (id: number) =>
    run(async () => {
      await remove(`/exercises/${id}`);
      setRemoving(undefined);
      reload();
    });

  return (
    <section className="card">
      <h2>Tes exercices</h2>
      <p className="muted">
        Une donne préparée à l&apos;avance, avec un ou plusieurs boards. Les cartes à venir restent
        cachées jusqu&apos;à leur street. Pour en créer un : « Nouvelle donne avec ces joueurs »,
        puis « En faire un exercice ».
      </p>
      {(error || failure) && <Notice tone="error">{failure ?? error}</Notice>}
      <ul className="simulation-list">
        {data?.map((exercise) => (
          <li key={exercise.id}>
            <b>{exercise.name}</b>
            <span className="muted">
              {exercise.stakes} · {count(exercise.boards, "board")}
            </span>
            <div className="turn-actions start-simulation">
              <button
                type="button"
                className="primary"
                onClick={() => launch(exercise.id)}
                disabled={busy}
              >
                Lancer
              </button>
              {removing === exercise.id ? (
                <>
                  <button type="button" onClick={() => erase(exercise.id)} disabled={busy}>
                    Confirmer la suppression
                  </button>
                  <button type="button" onClick={() => setRemoving(undefined)} disabled={busy}>
                    Garder
                  </button>
                </>
              ) : (
                <button type="button" onClick={() => setRemoving(exercise.id)} disabled={busy}>
                  Supprimer
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
