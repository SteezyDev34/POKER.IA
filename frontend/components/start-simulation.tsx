"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { messageOf, post, type Simulation } from "@/lib/api";
import { DealPicker, type Deal } from "./deal-picker";
import { Notice } from "./notice";

interface Props {
  handId: number;
  /** Nombre d'actions du vrai coup à garder. Absent : reprendre au tout début. */
  played?: number;
  /** Plus personne n'a à parler au moment affiché. */
  finished?: boolean;
}

/** Amène les joueurs d'une main dans le simulateur. */
export function StartSimulation({ handId, played, finished = false }: Props) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [picking, setPicking] = useState(false);
  const [error, setError] = useState<string>();

  async function start(mode: "replay" | "deal", deal: Deal = {}) {
    setBusy(true);
    setError(undefined);
    try {
      const body = { mode, actions: mode === "replay" ? (played ?? 0) : 0, ...deal };
      const { id } = await post<Simulation>(`/hands/${handId}/simulations`, body);
      router.push(`/simulateur/${id}`);
    } catch (failure) {
      setError(messageOf(failure));
      setBusy(false);
    }
  }

  return (
    <>
      <div className="start-simulation">
        <button
          type="button"
          onClick={() => start("replay")}
          disabled={busy || finished}
          title={finished ? "Reviens à un moment où quelqu'un doit parler" : undefined}
        >
          {played === undefined ? "Rejouer ce coup" : "Simuler à partir d'ici"}
        </button>
        <button type="button" onClick={() => setPicking(!picking)}
          aria-expanded={picking}
          disabled={busy}
        >
          Nouvelle donne avec ces joueurs
        </button>
      </div>
      {picking && (
        <DealPicker handId={handId} busy={busy} onDeal={(deal) => start("deal", deal)} />
      )}
      {error && <Notice tone="error">{error}</Notice>}
    </>
  );
}
