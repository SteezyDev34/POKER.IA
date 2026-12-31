import type { Metadata } from "next";
import { GLOSSARY, GROUPS, type Term, type TermId } from "@/lib/glossary";

export const metadata: Metadata = { title: "Lexique" };

export default function Page() {
  return (
    <div className="narrow stack">
      <h1>Lexique</h1>
      <p className="muted">
        Les termes utilisés dans POKER.IA : ce qu&apos;ils veulent dire, et à quoi sert de les
        analyser. Les repères sont des ordres de grandeur en cash game à 6 joueurs, pas des règles.
      </p>
      <nav className="card glossary-index" aria-label="Termes du lexique">
        {GROUPS.map(([group, ids]) => (
          <div key={group}>
            <h2>{group}</h2>
            <TermLinks ids={ids} />
          </div>
        ))}
      </nav>
      {GROUPS.map(([group, ids]) => (
        <section key={group} className="stack">
          <h2>{group}</h2>
          {ids.map((id) => (
            <Entry key={id} id={id} term={GLOSSARY[id]} />
          ))}
        </section>
      ))}
    </div>
  );
}

function Entry({ id, term }: { id: TermId; term: Term }) {
  return (
    <article id={id} className="card term">
      <h3>
        {term.name} {term.subtitle && <span className="muted small">{term.subtitle}</span>}
      </h3>
      <p>
        <b>{term.short}</b>
      </p>
      {term.details.map((paragraph) => (
        <p key={paragraph}>{paragraph}</p>
      ))}
      <h4>À quoi ça sert de l&apos;analyser</h4>
      <p>{term.use}</p>
      {term.benchmark && (
        <>
          <h4>Repère</h4>
          <p>{term.benchmark}</p>
        </>
      )}
      {term.counted && (
        <>
          <h4>Dans POKER.IA</h4>
          <p>{term.counted}</p>
        </>
      )}
      {term.related && (
        <div className="term-related">
          <span className="muted small">Voir aussi</span>
          <TermLinks ids={term.related as TermId[]} />
        </div>
      )}
    </article>
  );
}

function TermLinks({ ids }: { ids: TermId[] }) {
  return (
    <ul className="term-links">
      {ids.map((id) => (
        <li key={id}>
          <a href={`#${id}`}>{GLOSSARY[id].name}</a>
        </li>
      ))}
    </ul>
  );
}
