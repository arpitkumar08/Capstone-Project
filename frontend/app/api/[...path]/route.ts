const API = (process.env.NEXT_PUBLIC_API_BASE_URL || "https://capstone-project-zpqq.vercel.app/api/v1").replace(/\/+$/, "");

async function proxy(request: Request, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  const authorization = request.headers.get("authorization");
  if (!authorization?.startsWith("Token ")) return Response.json({ error: "Authentication required." }, { status: 401 });
  const incoming = new URL(request.url);
  const headers = new Headers({ Authorization: authorization });
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("Content-Type", contentType);
  const init: RequestInit & { duplex?: "half" } = { method: request.method, headers, cache: "no-store" };
  if (request.method !== "GET" && request.method !== "HEAD") {
    init.body = await request.arrayBuffer();
  }
  try {
    const response = await fetch(`${API}/${path.map(encodeURIComponent).join("/")}${incoming.search}`, init);
    return new Response(response.body, { status: response.status, headers: { "Content-Type": response.headers.get("content-type") || "application/json", ...(response.headers.get("content-disposition") ? { "Content-Disposition": response.headers.get("content-disposition")! } : {}) } });
  } catch {
    return Response.json({ error: "Procurement API is unavailable." }, { status: 503 });
  }
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
