const ALLOWED_HOSTS = new Set([
  "www.theverge.com", "theverge.com",
  "feeds.arstechnica.com", "arstechnica.com", "www.arstechnica.com",
  "techcrunch.com", "www.techcrunch.com",
  "www.wired.com", "wired.com",
  "www.technologyreview.com", "technologyreview.com",
  "www.engadget.com", "engadget.com",
  "hacker-news.firebaseio.com",
  "www.reddit.com", "reddit.com", "old.reddit.com", "api.reddit.com",
  "api.github.com", "api.scraperapi.com",
  "export.arxiv.org", "arxiv.org", "rss.arxiv.org",
  "api.gdeltproject.org",
  "newsapi.org", "www.newsapi.org",
  "content.guardianapis.com", "www.theguardian.com", "theguardian.com",
  "gnews.io", "www.gnews.io", "api.gnews.io",
  "newsdata.io", "www.newsdata.io", "api.newsdata.io",
  "www.gov.uk", "gov.uk",
  "ec.europa.eu",
  "www.whitehouse.gov", "whitehouse.gov",
  "www.nist.gov", "nist.gov",
  "www.ftc.gov", "ftc.gov",
  "www.zoomit.ir", "zoomit.ir",
  "digiato.com", "www.digiato.com",
  "www.youtube.com", "youtube.com", "www.googleapis.com",
  "www.bing.com", "bing.com",
]);

const MAX_TARGET_LENGTH = 4096;
const MAX_RESPONSE_BYTES = 3 * 1024 * 1024;
const MAX_REDIRECTS = 4;

function jsonError(status: number, error: string, extraHeaders: Record<string, string> = {}): Response {
  return new Response(JSON.stringify({ error }), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
      ...extraHeaders,
    },
  });
}

function constantTimeEqual(a: string, b: string): boolean {
  const encoder = new TextEncoder();
  const left = encoder.encode(a);
  const right = encoder.encode(b);
  let diff = left.length ^ right.length;
  const length = Math.max(left.length, right.length);
  for (let i = 0; i < length; i++) {
    diff |= (left[i] ?? 0) ^ (right[i] ?? 0);
  }
  return diff === 0;
}

function validateTarget(value: string, base?: URL): URL | null {
  if (!value || value.length > MAX_TARGET_LENGTH) return null;
  let target: URL;
  try {
    target = base ? new URL(value, base) : new URL(value);
  } catch {
    return null;
  }
  const host = target.hostname.toLowerCase().replace(/\.$/, "");
  if (target.protocol !== "https:" || target.username || target.password) return null;
  if (target.port && target.port !== "443") return null;
  if (!ALLOWED_HOSTS.has(host)) return null;
  target.hash = "";
  return target;
}

async function readBounded(response: Response): Promise<Uint8Array | null> {
  const statedLength = Number(response.headers.get("content-length") ?? "0");
  if (Number.isFinite(statedLength) && statedLength > MAX_RESPONSE_BYTES) return null;
  if (!response.body) return new Uint8Array();

  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > MAX_RESPONSE_BYTES) {
        await reader.cancel();
        return null;
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }

  const body = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return body;
}

Deno.serve(async (request: Request): Promise<Response> => {
  if (request.method !== "POST") return jsonError(405, "method_not_allowed");

  const expected = Deno.env.get("TEKNEWS_PROXY_TOKEN") ?? "";
  const supplied = request.headers.get("x-teknews-proxy-key") ?? "";
  if (!expected || !constantTimeEqual(supplied, expected)) {
    return jsonError(401, "unauthorized");
  }

  let body: { url?: unknown };
  try {
    const raw = await request.text();
    if (raw.length > 8192) return jsonError(413, "request_too_large");
    body = JSON.parse(raw);
  } catch {
    return jsonError(400, "invalid_json");
  }
  if (typeof body.url !== "string") return jsonError(400, "url_required");

  let current = validateTarget(body.url);
  if (!current) return jsonError(403, "upstream_not_allowed");

  const headers = new Headers({
    "accept": "application/rss+xml, application/atom+xml, application/xml, application/json, text/xml, text/html;q=0.8, */*;q=0.5",
    "user-agent": current.hostname.endsWith("reddit.com")
      ? "python:teknews-farsi:1.0 (read-only RSS collector)"
      : "Mozilla/5.0 (compatible; TekNewsCollector/1.0; +https://supabase.com)",
  });

  try {
    let upstream: Response | null = null;
    for (let hop = 0; hop <= MAX_REDIRECTS; hop++) {
      upstream = await fetch(current, {
        method: "GET",
        headers,
        redirect: "manual",
        signal: AbortSignal.timeout(25_000),
      });

      if (![301, 302, 303, 307, 308].includes(upstream.status)) break;
      const location = upstream.headers.get("location");
      if (!location || hop === MAX_REDIRECTS) {
        return jsonError(502, "redirect_limit_exceeded", {
          "x-teknews-upstream-host": current.hostname,
        });
      }
      const next = validateTarget(location, current);
      if (!next) return jsonError(502, "redirect_target_not_allowed", {
        "x-teknews-upstream-host": current.hostname,
      });
      current = next;
    }

    if (!upstream) return jsonError(502, "upstream_unavailable");
    const targetHost = current.hostname;
    const payload = await readBounded(upstream);
    if (!payload) return jsonError(413, "upstream_response_too_large", {
      "x-teknews-upstream-host": targetHost,
    });

    return new Response(payload, {
      status: upstream.status,
      headers: {
        "content-type": upstream.headers.get("content-type") ?? "application/octet-stream",
        "cache-control": "no-store",
        "x-content-type-options": "nosniff",
        "x-teknews-upstream-host": targetHost,
      },
    });
  } catch {
    // Avoid logging or returning the target URL; API URLs may contain provider keys.
    return jsonError(502, "upstream_fetch_failed", {
      "x-teknews-upstream-host": current.hostname,
    });
  }
});
