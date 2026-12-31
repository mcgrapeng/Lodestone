// ponytail: 2026-12 — non-loopback serves require `Authorization: Bearer` on
// every /api/* request. The browser has no CLI env, so the token is captured
// once from `?token=` (or #token) on boot, stored in localStorage, and the
// URL cleaned. Loopback serves ignore the header entirely.

const STORAGE_KEY = 'lodestone.token'

export function getToken(): string {
  try {
    return localStorage.getItem(STORAGE_KEY) || ''
  } catch {
    return ''
  }
}

export function setToken(token: string): void {
  try {
    if (token) localStorage.setItem(STORAGE_KEY, token)
    else localStorage.removeItem(STORAGE_KEY)
  } catch {
    /* private mode / storage disabled — header just stays unset */
  }
}

/** Capture `?token=` / `#token=` on first load, persist it, strip it from the URL. */
export function captureTokenFromUrl(): string {
  try {
    const url = new URL(window.location.href)
    const fromQuery = url.searchParams.get('token')
    const fromHash = new URLSearchParams(url.hash.replace(/^#/, '')).get('token')
    const token = fromQuery || fromHash || ''
    if (token) {
      setToken(token)
      url.searchParams.delete('token')
      const hash = new URLSearchParams(url.hash.replace(/^#/, ''))
      if (hash.has('token')) {
        hash.delete('token')
        url.hash = hash.toString() ? `#${hash.toString()}` : ''
      }
      window.history.replaceState(null, '', url.pathname + url.search + url.hash)
    }
  } catch {
    /* non-browser (test) — no-op */
  }
  return getToken()
}

export function withAuth(init: RequestInit = {}): RequestInit {
  const token = getToken()
  if (!token) return init
  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${token}`)
  return { ...init, headers }
}
