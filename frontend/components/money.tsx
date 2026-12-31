"use client";

import { createContext, useContext, useMemo, useSyncExternalStore, type ReactNode } from "react";
import { inBb, inCurrency, type Unit } from "@/lib/money";

const KEY = "simulator-unit";
const listeners = new Set<() => void>();
// Sert aussi quand le navigateur refuse d'enregistrer le choix.
let chosen: Unit | undefined;

function read(): Unit {
  if (chosen === undefined) {
    try {
      chosen = localStorage.getItem(KEY) === "currency" ? "currency" : "bb";
    } catch {
      chosen = "bb";
    }
  }
  return chosen;
}

function choose(unit: Unit) {
  chosen = unit;
  try {
    localStorage.setItem(KEY, unit);
  } catch {
    // Le choix vaut jusqu'à la fermeture de la page.
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

const MoneyContext = createContext(inBb);

/** Unité des montants. Hors du simulateur, ils restent en bb. */
export const useMoney = () => useContext(MoneyContext);

interface Props {
  bigBlind: number;
  currency: string;
  children: ReactNode;
}

export function MoneyProvider({ bigBlind, currency, children }: Props) {
  const unit = useSyncExternalStore(subscribe, read, () => "bb" as const);
  const money = useMemo(
    () => (unit === "bb" ? inBb : inCurrency(bigBlind, currency)),
    [unit, bigBlind, currency],
  );
  return <MoneyContext value={money}>{children}</MoneyContext>;
}

export function UnitSwitch({ bigBlind, currency }: Omit<Props, "children">) {
  const { unit } = useMoney();
  const options: [Unit, string][] = [
    ["bb", "bb"],
    ["currency", inCurrency(bigBlind, currency).symbol],
  ];
  return (
    <div className="tabs unit-switch" role="group" aria-label="Unité des montants">
      {options.map(([value, label]) => (
        <button key={value} type="button" aria-pressed={unit === value} onClick={() => choose(value)}>
          {label}
        </button>
      ))}
    </div>
  );
}
