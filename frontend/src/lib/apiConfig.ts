/**
 * API base URL resolution for the Jeseci Smart Learning Academy frontend.
 *
 * Resolution order:
 *   1. VITE_API_BASE_URL - set at build time by the deployment pipeline. This
 *      is the value that makes the static site talk to a real backend.
 *   2. http://localhost:8000 - local development against a local API server.
 *   3. The current origin - single-origin deployments that proxy the API
 *      paths through the same host.
 *
 * Vite statically replaces import.meta.env values during `vite build`, so the
 * backend URL is baked into the bundle. Changing the API URL therefore needs a
 * rebuild and redeploy of the static site, not only a restart.
 */

const LOCAL_DEVELOPMENT_HOSTNAMES = ['localhost', '127.0.0.1'];

/**
 * Strip trailing slashes so that callers can safely append "/walker/..." paths.
 */
function normalizeBaseUrl(value: string): string {
  return value.trim().replace(/\/+$/, '');
}

/**
 * Resolve the base URL used for every backend request.
 */
export function resolveApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL;

  if (typeof configured === 'string' && configured.trim().length > 0) {
    return normalizeBaseUrl(configured);
  }

  if (typeof window !== 'undefined') {
    const { hostname, protocol } = window.location;

    if (LOCAL_DEVELOPMENT_HOSTNAMES.includes(hostname)) {
      return 'http://localhost:8000';
    }

    return `${protocol}//${hostname}`;
  }

  return 'http://localhost:8000';
}

/**
 * The shared base URL for all API clients in the application.
 */
export const API_BASE_URL = resolveApiBaseUrl();

/**
 * True when the frontend was built against an explicitly configured API URL.
 */
export const HAS_EXPLICIT_API_BASE_URL =
  typeof import.meta.env.VITE_API_BASE_URL === 'string' &&
  import.meta.env.VITE_API_BASE_URL.trim().length > 0;
