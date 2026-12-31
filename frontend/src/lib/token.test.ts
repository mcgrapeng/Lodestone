import { afterEach, describe, expect, it } from 'vitest'
import { captureTokenFromUrl, getToken, setToken, withAuth } from './token'

describe('token', () => {
  afterEach(() => {
    localStorage.clear()
    window.history.replaceState(null, '', '/')
  })

  it('captures ?token=, stores it, and strips it from the URL', () => {
    window.history.replaceState(null, '', '/?token=s3cret&tab=hot#section')
    expect(captureTokenFromUrl()).toBe('s3cret')
    expect(getToken()).toBe('s3cret')
    expect(window.location.search).toBe('?tab=hot')
    expect(window.location.hash).toBe('#section')
  })

  it('captures #token= from the hash', () => {
    window.history.replaceState(null, '', '/#token=hashed')
    expect(captureTokenFromUrl()).toBe('hashed')
    expect(window.location.hash).toBe('')
  })

  it('withAuth adds the bearer header only when a token is set', () => {
    const bare = withAuth({ method: 'POST' })
    expect(new Headers(bare.headers).has('Authorization')).toBe(false)

    setToken('t0k')
    const authed = withAuth({ headers: { 'Content-Type': 'application/json' } })
    const headers = new Headers(authed.headers)
    expect(headers.get('Authorization')).toBe('Bearer t0k')
    expect(headers.get('Content-Type')).toBe('application/json')
  })

  it('setToken("") clears a stored token', () => {
    setToken('abc')
    setToken('')
    expect(getToken()).toBe('')
  })
})
