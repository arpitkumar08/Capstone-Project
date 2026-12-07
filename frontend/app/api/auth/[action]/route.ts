const API = (process.env.NEXT_PUBLIC_API_BASE_URL || "https://capstone-project-zpqq.vercel.app/api/v1").replace(/\/+$/, "");

export async function POST(request: Request, context: { params: Promise<{ action: string }> }) {
  const { action } = await context.params;
  if (!["login", "register", "logout"].includes(action)) return Response.json({ error: "Unknown authentication action." }, { status: 404 });
  try {
    const response = await fetch(`${API}/auth/${action}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(request.headers.get("authorization") ? { Authorization: request.headers.get("authorization")! } : {}) },
      body: await request.text(),
      cache: "no-store",
    });
    return new Response(await response.text(), { status: response.status, headers: { "Content-Type": response.headers.get("content-type") || "application/json" } });
  } catch {
    return Response.json({ error: "Authentication service is unavailable." }, { status: 503 });
  }
}

export async function GET(request: Request) {
  try {
    const response = await fetch(`${API}/auth/me`, { headers: { Authorization: request.headers.get("authorization") || "" }, cache: "no-store" });
    return new Response(await response.text(), { status: response.status, headers: { "Content-Type": response.headers.get("content-type") || "application/json" } });
  } catch {
    return Response.json({ error: "Authentication service is unavailable." }, { status: 503 });
  }
}

export async function DELETE(request: Request) {
  try {
    const response = await fetch(`${API}/auth/logout`, { method: "POST", headers: { Authorization: request.headers.get("authorization") || "", "Content-Type": "application/json" }, body: "{}", cache: "no-store" });
    return new Response(await response.text(), { status: response.status, headers: { "Content-Type": response.headers.get("content-type") || "application/json" } });
  } catch {
    return Response.json({ error: "Authentication service is unavailable." }, { status: 503 });
  }
}
