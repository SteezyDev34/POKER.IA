import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { STATS } from "./format.ts";
import { GLOSSARY, GROUPS, styleTerm, type Term } from "./glossary.ts";

const terms: Record<string, Term> = GLOSSARY;

test("chaque terme est affiché une seule fois dans le lexique", () => {
  const shown = GROUPS.flatMap(([, ids]) => ids);
  assert.deepEqual(shown.toSorted(), Object.keys(terms).toSorted());
});

test("les termes liés existent", () => {
  for (const [id, { related = [] }] of Object.entries(terms)) {
    for (const other of related) {
      assert.ok(other in terms && other !== id, `${id} renvoie vers ${other}`);
    }
  }
});

test("chaque stat a sa définition, sous le même nom", () => {
  for (const [stat, name] of STATS) assert.equal(terms[stat]?.name, name);
});

test("chaque style de l'API a sa définition", () => {
  const config = readFileSync(
    new URL("../../backend/app/stats/profiles.toml", import.meta.url),
    "utf8",
  );
  const styles = [...config.matchAll(/^name = "(.+)"$/gm)].map(([, name]) => name);
  assert.ok(styles.length > 0);
  for (const style of styles) assert.ok(styleTerm(style), `« ${style} » manque au lexique`);
});
