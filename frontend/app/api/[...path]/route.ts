/** Transmet les demandes de la page à l'API Python, qui n'est pas exposée au navigateur. */

const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

/** Le navigateur n'envoie pas « sec-fetch-site » à http://poker-ia.local : comparer aussi l'origine. */
function fromAnotherSite(headers: Headers) {
  if (headers.get("sec-fetch-site") === "cross-site") return true;
  const origin = headers.get("origin");
  return origin !== null && origin.replace(/^https?:\/\//, "") !== headers.get("host");
}

async function forward(request: Request, { params }: RouteContext<"/api/[...path]">) {
  // Un autre site ouvert dans le navigateur ne doit rien pouvoir déclencher ici.
  if (fromAnotherSite(request.headers)) {
    return Response.json({ detail: "Demande refusée." }, { status: 403 });
  }
  const { path } = await params;
  const url = new URL(path.map(encodeURIComponent).join("/"), `${API_URL}/`);
  url.search = new URL(request.url).search;

  const contentType = request.headers.get("content-type");
  const options: RequestInit & { duplex: "half" } = {
    method: request.method,
    headers: contentType ? { "content-type": contentType } : {},
    body: request.body,
    cache: "no-store",
    duplex: "half",
  };
  try {
    const response = await fetch(url, options);
    return new Response(response.body, {
      status: response.status,
      headers: { "content-type": response.headers.get("content-type") ?? "text/plain" },
    });
  } catch {
    return Response.json(
      { detail: "L'API ne répond pas. Vérifier qu'elle est lancée (voir le README)." },
      { status: 502 },
    );
  }
}

export { forward as GET, forward as POST, forward as PUT, forward as DELETE };
