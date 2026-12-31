import type { components } from "./schema";

type Schemas = components["schemas"];
export type Advice = Schemas["Advice"];
export type Action = Schemas["HandAction"];
export type ActionType = Schemas["ActionType"];
export type AverageOpponent = Schemas["AverageOpponent"];
export type CoachEvent = Schemas["CoachEvent"];
export type CoachState = Schemas["CoachState"];
export type Dashboard = Schemas["HeroDashboard"];
export type Decision = Schemas["Decision"];
export type Exercise = Schemas["ExerciseSummary"];
export type FolderCheck = Schemas["FolderCheck"];
export type Hand = Schemas["HandDetail"];
export type HandPage = Schemas["HandPage"];
export type HandPlayer = Schemas["HandPlayerDetail"];
export type ImportResult = Schemas["ImportResult"];
export type OpponentStat = Schemas["OpponentStat"];
export type OpponentsReport = Schemas["OpponentsReport"];
export type ProfileStat = Schemas["ProfileStat"];
export type RangeAction = Schemas["RangeAction"];
export type RangeBook = Schemas["RangeBook"];
export type RangeChart = Schemas["RangeChart"];
export type RangePosition = Schemas["RangePosition"];
export type ReviewedDecision = Schemas["ReviewedDecision"];
export type SessionHand = Schemas["SessionHand"];
export type Settings = Schemas["SettingsResponse"];
export type Simulation = Schemas["SimulationDetail"];
export type SimulationCoach = Schemas["SimulationCoach"];
export type SimulationSummary = Schemas["SimulationSummary"];
export type Stat = Schemas["Stat"];
export type Street = Schemas["Street"];
export type StyleLimits = Schemas["Range"];
export type StyleRule = Schemas["ProfileRule"];
export type TablePlayer = Schemas["TablePlayer"];
export type Verdict = Schemas["Verdict"];

/** Ce qu'il faut d'une main, vraie ou simulée, pour dessiner la table. */
export type TableHand = Pick<Hand, "max_seats" | "button_seat" | "players">;

/** Échec dont le message peut être montré tel quel. */
export class ApiError extends Error {}

async function send(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch (error) {
    if (init?.signal?.aborted) throw error;
    throw new ApiError("L'interface ne répond plus. Vérifier qu'elle est toujours lancée.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    throw new ApiError(
      typeof detail === "string" ? detail : `La demande a échoué (erreur ${response.status}).`,
    );
  }
  return response;
}

export async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  return (await send(path, { signal })).json();
}

export async function post<T>(path: string, body?: unknown, method = "POST"): Promise<T> {
  const json = { "content-type": "application/json" };
  const init = body === undefined ? {} : { headers: json, body: JSON.stringify(body) };
  return (await send(path, { method, ...init })).json();
}

export async function remove(path: string): Promise<void> {
  await send(path, { method: "DELETE" });
}

export async function upload<T>(path: string, files: FileList): Promise<T> {
  const body = new FormData();
  for (const file of files) body.append("files", file);
  return (await send(path, { method: "POST", body })).json();
}

/** Envoie une demande au coach et signale chaque étape. Se termine avec la réponse complète. */
export async function follow(
  path: string,
  body: unknown,
  onEvent: (event: CoachEvent) => void,
): Promise<void> {
  const response = await send(path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      const lines = (pending + value).split("\n");
      pending = lines.pop()!;
      for (const line of lines) {
        const event: CoachEvent = JSON.parse(line);
        if (event.type === "error") throw new ApiError(event.detail);
        onEvent(event);
        if (event.type === "done") return;
      }
    }
  } catch (error) {
    if (error instanceof ApiError) throw error;
  }
  throw new ApiError(
    "La connexion a été coupée. La demande continue peut-être : recharger la page dans un moment.",
  );
}

export function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : "Erreur inattendue. Recharger la page.";
}
