// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import App from './App'
import { queryClient } from './queryClient'

const response = (body: unknown, status = 200) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => body,
}) as Response

const fetchMock = vi.fn(async (input: RequestInfo | URL, _options?: RequestInit) => {
  const url = new URL(String(input))
  if (url.pathname === '/api/auth/me') return response({ detail: 'Authentication required' }, 401)
  if (url.pathname === '/api/matches/demo') {
    return response({
      match: { id: 'demo', title: 'Sample match', teamA: 'Team A', teamB: 'Team B', status: 'completed', isDemo: true },
      innings: null,
      recent: [],
      latestSeq: 0,
    })
  }
  if (url.pathname === '/api/cricket/matches') return response({ matches: [], updatedAt: null })
  if (url.pathname === '/api/matches/demo/ask') {
    return response({
      answer: 'The result uses only the supplied demo match data.',
      mode: 'ai',
      contextSource: 'synthetic demo simulator',
      source: 'Google Gemini',
    })
  }
  return response({})
})

beforeEach(() => {
  cleanup()
  queryClient.clear()
  window.history.replaceState({}, '', '/')
  localStorage.clear()
  fetchMock.mockClear()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('BallByAI', () => {
  it('renders navigation and navigates to Ask the Match', async () => {
    render(<App />)
    const navigation = screen.getByRole('navigation', { name: 'Primary navigation' })
    expect(navigation.textContent).toContain('BallByAI')
    expect(navigation.textContent).toContain('Live')

    fireEvent.click(screen.getByRole('link', { name: 'Ask' }))
    expect(await screen.findByRole('heading', { name: 'Ask the Match' })).toBeTruthy()
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/api/cricket/matches'),
        expect.objectContaining({ credentials: 'include' }),
      )
    })
  })

  it('shows the source of a generated Ask response', async () => {
    window.history.replaceState({}, '', '/ask')
    render(<App />)
    fireEvent.change(screen.getByPlaceholderText('Who is the top scorer?'), {
      target: { value: 'What is the match result?' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))

    expect(await screen.findByText('The result uses only the supplied demo match data.')).toBeTruthy()
    expect(screen.getByText('AI-generated response · synthetic demo simulator')).toBeTruthy()
  })

  it('redirects protected pages to profile when no session exists', async () => {
    window.history.replaceState({}, '', '/predictions')
    render(<App />)

    expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeTruthy()
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/api/auth/me'),
      expect.objectContaining({ credentials: 'include' }),
    )
  })

  it('shows provider quota errors instead of fabricating match data', async () => {
    window.history.replaceState({}, '', '/matches')
    fetchMock.mockImplementation(async (input: RequestInfo | URL) => {
      const url = new URL(String(input))
      if (url.pathname === '/api/cricket/matches') {
        return response({ detail: 'Cricket data provider quota reached.' }, 429)
      }
      if (url.pathname === '/api/auth/me') return response({ detail: 'Authentication required' }, 401)
      return response({})
    })
    render(<App />)

    expect(await screen.findByText('Cricket data provider quota reached.')).toBeTruthy()
    expect(screen.queryByText(/India vs Australia/)).toBeNull()
  })

  it('refreshes the displayed prediction over after the match advances', async () => {
    let matchRequests = 0
    let matchAdvanced = false
    fetchMock.mockImplementation(async (input: RequestInfo | URL, options?: RequestInit) => {
      const url = new URL(String(input))
      if (url.pathname === '/api/auth/me') return response({ user: { id: 'fan-1', name: 'Fan', role: 'fan' } })
      if (url.pathname === '/api/matches/demo') {
        matchRequests += 1
        return response({
          match: { id: 'demo', title: 'Sample match', teamA: 'Team A', teamB: 'Team B', status: 'live', isDemo: true },
          innings: {
            number: 1,
            battingTeam: 'Team A',
            bowlingTeam: 'Team B',
            runs: 40,
            wickets: 1,
            overs: matchAdvanced ? 6 : 5.5,
            runRate: 6.6,
            extras: 0,
          },
          recent: [],
          latestSeq: 0,
        })
      }
      if (url.pathname === '/api/matches/demo/predictions' && options?.method === 'POST') {
        matchAdvanced = true
        return response({ detail: 'Predictions can only be submitted for over 7' }, 409)
      }
      if (url.pathname === '/api/cricket/matches') return response({ matches: [], updatedAt: null })
      return response({})
    })
    window.history.replaceState({}, '', '/predictions')
    render(<App />)

    const overSix = (_content: string, element: Element | null) => element?.textContent?.replace(/\s+/g, ' ').trim() === 'DEMO · Choose the runs India will score in over 6.'
    const overSeven = (_content: string, element: Element | null) => element?.textContent?.replace(/\s+/g, ' ').trim() === 'DEMO · Choose the runs India will score in over 7.'
    expect(await screen.findByText(overSix)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Submit DEMO prediction' }))

    expect(await screen.findByText('The match advanced before your prediction was accepted. Updating the current over; please try again.')).toBeTruthy()
    expect(await screen.findByText(overSeven)).toBeTruthy()
    expect(matchRequests).toBeGreaterThan(1)
  })

  it('clears previously stored bearer tokens during the cookie-session migration', async () => {
    localStorage.setItem('ballbyai_token', 'legacy-token')
    render(<App />)

    await waitFor(() => expect(localStorage.getItem('ballbyai_token')).toBeNull())
  })

  it('clears the password field after logout', async () => {
    fetchMock.mockImplementation(async (input: RequestInfo | URL) => {
      const url = new URL(String(input))
      if (url.pathname === '/api/auth/me') return response({ detail: 'Authentication required' }, 401)
      if (url.pathname === '/api/auth/login') return response({ user: { id: 'fan-1', name: 'Fan', role: 'fan' } })
      if (url.pathname === '/api/auth/logout') return response({ status: 'signed_out', revoked: true })
      return response({})
    })
    window.history.replaceState({}, '', '/profile')
    render(<App />)
    await screen.findByRole('heading', { name: 'Welcome back' })
    fireEvent.change(screen.getByPlaceholderText('Email'), { target: { value: 'fan@example.com' } })
    fireEvent.change(screen.getByPlaceholderText('Password'), { target: { value: 'TemporaryPassword123!' } })
    fireEvent.click(screen.getByRole('button', { name: 'Log in' }))
    await screen.findByText('You are signed in to BallByAI.')
    fireEvent.click(screen.getByRole('button', { name: 'Log out' }))

    expect(await screen.findByText('Signed out; session revoked')).toBeTruthy()
    expect((screen.getByPlaceholderText('Password') as HTMLInputElement).value).toBe('')
  })

  it('confirms account deactivation and sends the admin status update', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    fetchMock.mockImplementation(async (input: RequestInfo | URL, options?: RequestInit) => {
      const url = new URL(String(input))
      if (url.pathname === '/api/auth/me') {
        return response({ user: { id: 'admin-1', name: 'Admin', role: 'admin' } })
      }
      if (url.pathname === '/api/admin/overview') {
        return response({ users: 1, matches: 1, chatMessages: 0, predictions: 0, deliveries: 0 })
      }
      if (url.pathname === '/api/admin/users') {
        return response({ users: [{ id: 'fan-1', name: 'Fan', email: 'fan@example.com', role: 'fan', isActive: true }] })
      }
      if (url.pathname === '/api/admin/matches') return response({ matches: [] })
      if (url.pathname === '/api/admin/chat') return response({ messages: [] })
      if (url.pathname === '/api/admin/predictions') return response({ predictions: [] })
      if (url.pathname === '/api/admin/audit-logs') return response({ auditLogs: [] })
      if (url.pathname === '/api/admin/users/fan-1/status' && options?.method === 'PATCH') {
        return response({ id: 'fan-1', isActive: false })
      }
      return response({})
    })
    window.history.replaceState({}, '', '/admin')
    render(<App />)

    await screen.findByRole('heading', { name: 'Administration' })
    fireEvent.click(await screen.findByRole('button', { name: 'Deactivate' }))

    expect(confirm).toHaveBeenCalledWith('Confirm deactivating this account?')
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/api/admin/users/fan-1/status'),
        expect.objectContaining({
          method: 'PATCH',
          body: JSON.stringify({ is_active: false }),
          credentials: 'include',
        }),
      )
    })
  })
})
