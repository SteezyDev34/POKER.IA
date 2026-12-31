"use client";

import { useState, type FormEvent, type KeyboardEvent } from "react";
import Markdown from "react-markdown";
import { follow, messageOf, type CoachState } from "@/lib/api";
import { CoachProgress } from "./coach-progress";
import { useMoney } from "./money";
import { Notice } from "./notice";

type Exchange = CoachState["exchanges"][number];

interface Props {
  /** Route qui répond à la question, avec suivi. */
  path: string;
  /** Ce que la route demande en plus de la question. */
  body?: Record<string, unknown>;
  exchanges: Exchange[];
  /** Question dont la réponse se prépare, d'après l'API. */
  pendingQuestion: string | null;
  label: string;
  placeholder: string;
  ready?: boolean;
  onChanged: () => void;
}

interface Pending {
  question: string;
  steps: (string | null)[];
  /** Réponse en cours d'écriture. */
  draft: string;
  /** La réponse est enregistrée : l'afficher jusqu'à ce que la liste soit relue. */
  runId?: number;
}

export function Chat(props: Props) {
  const { path, body, exchanges, pendingQuestion, label, placeholder, ready, onChanged } = props;
  const [text, setText] = useState("");
  const [asked, setAsked] = useState<Pending>();
  const [error, setError] = useState<string>();

  const saved = exchanges.some((exchange) => exchange.run_id === asked?.runId);
  const pending =
    (saved ? undefined : asked) ??
    (pendingQuestion === null
      ? undefined
      : { question: pendingQuestion, steps: [], draft: "" });
  const busy = pending !== undefined;

  async function ask(event?: FormEvent) {
    event?.preventDefault();
    const question = text.trim();
    if (!question || busy || !ready) return;
    setText("");
    setError(undefined);
    let current: Pending = { question, steps: [], draft: "" };
    setAsked(current);
    try {
      await follow(path, { ...body, question }, (received) => {
        if (received.type === "step") {
          // Le texte écrit avant un outil n'était pas la réponse.
          current = { ...current, steps: [...current.steps, received.tool], draft: "" };
        } else if (received.type === "text") {
          current = { ...current, draft: current.draft + received.text };
        } else if (received.type === "done" && "answer" in received.result) {
          const { answer, run_id } = received.result;
          current = { ...current, draft: answer, runId: run_id };
        }
        setAsked(current);
      });
    } catch (failure) {
      setError(messageOf(failure));
      setText(question);
      setAsked(undefined);
    }
    onChanged();
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      ask();
    }
  }

  return (
    <section className="card">
      <h2>Demander au coach</h2>
      <div className="chat">
        <Exchanges exchanges={exchanges} />
        {pending && (
          <div className="exchange">
            <p className="question">{pending.question}</p>
            {pending.draft ? <Answer text={pending.draft} /> : <CoachProgress steps={pending.steps} />}
          </div>
        )}
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      <form onSubmit={ask} className="chat-form">
        <textarea
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          rows={2}
          maxLength={4000}
          aria-label={label}
          placeholder={
            ready === false
              ? "Le coach n'est pas connecté (voir les réglages)."
              : placeholder
          }
          disabled={ready === false}
        />
        <button type="submit" className="primary" disabled={busy || !ready || !text.trim()}>
          Envoyer
        </button>
      </form>
      <p className="muted small">Chaque question consomme l&apos;IA choisie dans les réglages.</p>
    </section>
  );
}

/** Questions déjà posées, avec leurs réponses. */
export function Exchanges({ exchanges }: { exchanges: Exchange[] }) {
  return exchanges.map((exchange) => (
    <div key={exchange.run_id} className="exchange">
      <p className="question">{exchange.question}</p>
      <Answer text={exchange.answer} />
      {exchange.unverified_numbers.length > 0 && (
        <p className="warning small">
          ⚠ Chiffres non vérifiés : <Unverified numbers={exchange.unverified_numbers} />
        </p>
      )}
    </div>
  ));
}

/** Les chiffres sont ceux que le coach a écrits : en euros, préciser leur unité. */
export function Unverified({ numbers }: { numbers: string[] }) {
  const { unit } = useMoney();
  return `${numbers.join(" ; ")}${unit === "bb" ? "" : " (en bb ou en %)"}`;
}

function Answer({ text }: { text: string }) {
  const money = useMoney();
  return (
    <div className="answer">
      {/* Une image pourrait appeler un site extérieur sans qu'on le voie. */}
      <Markdown disallowedElements={["img"]}>{money.text(text)}</Markdown>
    </div>
  );
}
