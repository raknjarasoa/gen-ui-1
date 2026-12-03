/** The browser's door to app-api: REST under /api, proxied by Angular to port 8103 (proxy.conf.json). */
export async function api<T>(path: string, body?: unknown): Promise<T> {
  const init: RequestInit =
    body === undefined
      ? {}
      : { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) };
  const response = await fetch(`/api${path}`, init);
  if (!response.ok) {
    const error = (await response.json().catch(() => ({}))) as { detail?: string };
    throw new Error(error.detail ?? `${path} : HTTP ${response.status}`);
  }
  return (await response.json()) as T;
}
