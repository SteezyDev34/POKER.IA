"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { GLOSSARY, type TermId } from "@/lib/glossary";

const MARGIN = 8;
// Le temps d'amener la souris du « ? » jusqu'au lien.
const CLOSE_DELAY = 200;

// Une seule bulle ouverte à la fois.
let hideCurrent: (() => void) | undefined;

/** « ? » qui montre la définition au survol, au clavier ou au toucher. */
export function TermHelp({ term }: { term: TermId }) {
  const { name, short } = GLOSSARY[term];
  const id = useId();
  const root = useRef<HTMLSpanElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const bubble = useRef<HTMLSpanElement>(null);
  const timer = useRef<number>(undefined);
  const [open, setOpen] = useState(false);

  const hide = useCallback(() => {
    window.clearTimeout(timer.current);
    if (bubble.current?.matches(":popover-open")) bubble.current.hidePopover();
  }, []);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  // Échap ou un clic ailleurs ferme la bulle.
  useEffect(() => {
    if (!open) return;
    const listeners = new AbortController();
    const { signal } = listeners;
    document.addEventListener("keydown", (event) => event.key === "Escape" && hide(), { signal });
    document.addEventListener(
      "pointerdown",
      (event) => !root.current?.contains(event.target as Node) && hide(),
      { signal },
    );
    return () => listeners.abort();
  }, [open, hide]);

  function show() {
    window.clearTimeout(timer.current);
    const box = bubble.current;
    if (!box || !button.current || box.matches(":popover-open")) return;
    hideCurrent?.();
    hideCurrent = hide;
    box.showPopover();
    // Sous le « ? », ou au-dessus s'il n'y a pas la place, sans sortir de l'écran.
    const anchor = button.current.getBoundingClientRect();
    const { width, height } = box.getBoundingClientRect();
    const right = document.documentElement.clientWidth - width - MARGIN;
    const left = Math.max(MARGIN, Math.min(anchor.left + anchor.width / 2 - width / 2, right));
    const below = anchor.bottom + MARGIN;
    const above = anchor.top - MARGIN - height;
    const top = below + height > window.innerHeight && above >= 0 ? above : below;
    box.style.left = `${left + window.scrollX}px`;
    box.style.top = `${top + window.scrollY}px`;
  }

  return (
    <span
      ref={root}
      className="help"
      onPointerEnter={(event) => event.pointerType === "mouse" && show()}
      onPointerLeave={(event) => {
        if (event.pointerType === "mouse") timer.current = window.setTimeout(hide, CLOSE_DELAY);
      }}
      onFocus={show}
      onBlur={(event) => !event.currentTarget.contains(event.relatedTarget) && hide()}
    >
      <button
        ref={button}
        type="button"
        aria-label={`Définition : ${name}`}
        aria-expanded={open}
        aria-describedby={open ? id : undefined}
        onClick={show}
      >
        ?
      </button>
      {/* « manual » : une bulle « auto » rend le focus en se fermant, ce qui la rouvrirait. */}
      <span
        ref={bubble}
        popover="manual"
        className="help-bubble"
        onToggle={(event) => setOpen(event.newState === "open")}
      >
        <strong>{name}</strong>
        <span id={id}>{short}</span>
        {/* Lien ordinaire et non <Link> : lui seul met en avant le terme visé (:target). */}
        <a href={`/lexique#${term}`}>Plus d&apos;infos</a>
      </span>
    </span>
  );
}
