// SPDX-License-Identifier: MIT
// Small HTTP helpers shared by the Edge Functions.

export function json(status: number, body: unknown, headers: HeadersInit = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

export function error(status: number, message: string): Response {
  return json(status, { ok: false, error: message });
}

/** Reads the body as bytes, refusing anything larger than maxBytes. */
export async function readBody(req: Request, maxBytes: number): Promise<Uint8Array | Response> {
  const declared = Number(req.headers.get("content-length") ?? "0");
  if (declared > maxBytes) return error(413, `body larger than ${maxBytes} bytes`);
  const buf = new Uint8Array(await req.arrayBuffer());
  if (buf.byteLength > maxBytes) return error(413, `body larger than ${maxBytes} bytes`);
  return buf;
}
