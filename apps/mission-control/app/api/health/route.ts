export async function GET(): Promise<Response> {
  return Response.json(
    { ok: true, status: "ok", service: "mission-control" },
    {
      status: 200,
      headers: { "Cache-Control": "no-store" },
    },
  );
}
