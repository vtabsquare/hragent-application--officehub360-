// Plan 20 (1): no screen waits forever on a request. After `ms` the request is aborted and the promise rejects
// with a readable message, so the caller can show "Could not load. Retry" instead of a spinner.
export const DEFAULT_TIMEOUT_MS = 20000;

export class FetchTimeoutError extends Error {
  constructor(ms) {
    super(`The server did not answer within ${Math.round(ms / 1000)} s.`);
    this.name = 'FetchTimeoutError';
  }
}

export async function fetchWithTimeout(url, options = {}, ms = DEFAULT_TIMEOUT_MS) {
  const controller = new AbortController();
  const outer = options.signal;
  if (outer) {
    if (outer.aborted) controller.abort();
    else outer.addEventListener('abort', () => controller.abort(), { once: true });
  }
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, ms);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } catch (err) {
    if (timedOut) throw new FetchTimeoutError(ms);
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

/** JSON body of a reply, or an Error that says what went wrong (HTML instead of JSON usually means the backend
 *  was not restarted after a checkout and does not know the route yet). */
export async function readJson(res) {
  const text = await res.text();
  try {
    return text ? JSON.parse(text) : {};
  } catch {
    const hint = /^\s*</.test(text) ? ' The server sent a web page instead of data: restart the backend.' : '';
    throw new Error(`Unexpected reply from the server (${res.status}).${hint}`);
  }
}
