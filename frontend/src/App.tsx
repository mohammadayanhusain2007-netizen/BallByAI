import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { QueryClientProvider, useQuery, useQueryClient } from '@tanstack/react-query'
import { BrowserRouter, Navigate, NavLink, Route, Routes, useSearchParams } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Activity, BarChart3, MessageCircle, Radio, Trophy, UserRound, Zap } from 'lucide-react'
import { queryClient } from './queryClient'
import './App.css'

const LOCAL_API_HOST = window.location.hostname === '127.0.0.1'
  ? 'http://127.0.0.1:8000'
  : window.location.hostname === 'localhost'
    ? 'http://localhost:8000'
    : window.location.origin
const API = (import.meta.env.VITE_API_BASE_URL || LOCAL_API_HOST).replace(/\/$/, '')
type Ball = { seq: number; over?: number; runs: number; isWicket: boolean; isWide: boolean; isNoball: boolean; text: string; commentary?: string; batsman?: string; bowler?: string; ball?: number }
type MatchState = {
  match: { id: string; title: string; teamA: string; teamB: string; status: string; format?: string; isDemo?: boolean; source?: string }
  innings: { number: number; battingTeam: string; bowlingTeam: string; runs: number; wickets: number; overs: number; runRate: number; extras: number; target?: number; requiredRunRate?: number } | null
  recent: Ball[]
  commentary?: string
  latestSeq?: number
}
type ProviderMatch = {
  id: string
  title: string
  teams: string[]
  format?: string
  status: 'live' | 'upcoming' | 'completed'
  statusText?: string
  venue?: string
  date?: string
  scores: { inning?: string; r?: number; w?: number; o?: number }[]
  source: string
  isDemo: false
}

async function api(path: string, options: RequestInit = {}) {
  let response: Response
  try {
    response = await fetch(`${API}${path}`, {
      ...options,
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...options.headers },
    })
  } catch {
    throw new Error('Unable to reach the server. Please verify the backend is running.')
  }
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    if (response.status === 401 && !path.includes('/api/auth/login') && !path.includes('/api/auth/signup')) {
      localStorage.removeItem('ballbyai_token')
      window.dispatchEvent(new Event('ballbyai:auth-expired'))
    }
    const detail = typeof data.detail === 'string' ? data.detail : 'Request failed'
    throw new Error(detail)
  }
  return data
}

function useMatch() {
  return useQuery<MatchState>({
    queryKey: ['match', 'demo'],
    queryFn: () => api('/api/matches/demo'),
    refetchInterval: 3000,
  })
}

function Nav() {
  const items = [
    ['/', 'Home', Activity], ['/matches', 'Live', Radio], ['/scorecard', 'Scorecard', BarChart3],
    ['/predictions', 'Predictions', Zap], ['/leaderboard', 'Leaderboard', Trophy],
    ['/chat', 'Fan Chat', MessageCircle], ['/ask', 'Ask', UserRound], ['/admin', 'Admin', Activity],
  ] as const
  return <nav className="side-nav" aria-label="Primary navigation">
    <NavLink to="/" className="brand"><span className="brand-mark">B</span><div><strong>BallByAI</strong><small>Cricket Meets Intelligence.</small></div></NavLink>
    <div className="nav-items">{items.slice(1).map(([path, label, Icon]) => (
      <NavLink key={path} to={path} className={({ isActive }) => isActive ? 'nav-item active' : 'nav-item'}>
        <Icon size={18} /><span>{label}</span>
      </NavLink>
    ))}</div>
  </nav>
}

function ScoreCard({ state }: { state: MatchState }) {
  const innings = state.innings
  const lastBall = [...state.recent].reverse().find(ball => ball.batsman || ball.bowler)
  const isLive = state.match.status === 'live'
  const status = state.match.isDemo
    ? `DEMO · ${isLive ? 'LIVE' : state.match.status.toUpperCase()}`
    : isLive ? 'LIVE' : state.match.status.toUpperCase()
  return <section className="score-card">
    <div className="score-head">
      <div className="match-kicker"><span className={isLive ? 'live-dot' : 'status-dot'} />{status}<span className="format-tag">{state.match.format || 'T20'}</span><span className="match-title">{state.match.title}</span></div>
      <span className="innings-label">INNINGS {innings?.number ?? '—'}</span>
    </div>
    {state.match.isDemo && (innings?.number ?? 0) > 2 && <p className="muted">Archived synthetic simulator history; this is not a real match feed.</p>}
    {innings ? <>
      <div className="scoreboard">
        <div className="batting-side"><span className="batting-label">BATTING</span><div className="team"><div className="crest">{innings.battingTeam.slice(0, 3).toUpperCase()}</div><strong>{innings.battingTeam}</strong></div></div>
        <div className="score"><strong>{innings.runs}<span>/{innings.wickets}</span></strong><small>{innings.overs.toFixed(1)} <span>OVERS</span></small></div>
        <div className="score-stats"><div><span>RUN RATE</span><strong>{innings.runRate.toFixed(2)}</strong></div>{innings.target ? <div><span>REQUIRED</span><strong>{innings.requiredRunRate?.toFixed(2) ?? '—'}</strong></div> : <div><span>EXTRAS</span><strong>{innings.extras}</strong></div>}</div>
      </div>
      {innings.target && <div className="target">Target <strong>{innings.target}</strong><span>Chasing {innings.battingTeam}</span></div>}
      {lastBall && <div className="player-line"><span>LAST DELIVERY</span><strong>{lastBall.batsman || '—'}</strong><span>vs</span><strong>{lastBall.bowler || '—'}</strong></div>}
    </> : <p>Preparing match data…</p>}
  </section>
}

function MatchesPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [status, setStatus] = useState('all')
  const selectedMatch = searchParams.get('match') || ''
  const setSelectedMatch = (matchId: string) => {
    const next = new URLSearchParams(searchParams)
    if (matchId) next.set('match', matchId)
    else next.delete('match')
    setSearchParams(next)
  }
  const { data, error, isLoading } = useQuery({
    queryKey: ['provider-matches', status],
    queryFn: () => api(`/api/cricket/matches${status === 'all' ? '' : `?status=${status}`}`),
    retry: false,
    staleTime: 10000,
    refetchInterval: 15000,
  })
  const providerScorecard = useQuery({
    queryKey: ['provider-scorecard', selectedMatch],
    queryFn: () => api(`/api/cricket/matches/${encodeURIComponent(selectedMatch)}/scorecard`),
    enabled: Boolean(selectedMatch),
    retry: false,
  })
  return <section className="page-content">
    <div className="page-heading"><span className="section-eyebrow">OFFICIAL PROVIDER DATA</span><h1>Cricket matches</h1><p>Live, upcoming, and completed matches returned by Cricket Data API.</p>{data?.updatedAt && <small>Updated {new Date(data.updatedAt).toLocaleTimeString()}</small>}</div>
    {data?.stale && <p className="error-text">Provider is temporarily unavailable. This is the last successful snapshot from {data.updatedAt ? new Date(data.updatedAt).toLocaleString() : 'an earlier update'} and may be out of date.</p>}
    <div className="bucket-grid">{['all','live','upcoming','completed'].map(value => <button key={value} className={status === value ? 'selected' : ''} onClick={() => setStatus(value)}>{value[0].toUpperCase()+value.slice(1)}</button>)}</div>
    {isLoading && <p className="loading">Loading provider matches…</p>}
    {error && <p className="error-state">{(error as Error).message}</p>}
    {!isLoading && !error && data?.matches?.length === 0 && <p className="muted">The provider returned no current matches.</p>}
    <div className="provider-match-list">{(data?.matches || []).map((match: { id: string; title: string; teams: string[]; format?: string; status?: string; venue?: string; scores?: { inning?: string; r?: number; w?: number; o?: number }[] }) =>
      <article className="side-section" key={match.id}>
        <div className="section-heading"><div><span className="section-eyebrow">{match.format || 'MATCH'} · {match.status || 'Status unavailable'}</span><h2>{match.title}</h2></div></div>
        <p>{match.teams.join(' vs ') || 'Teams unavailable'}{match.venue ? ` · ${match.venue}` : ''}</p>
        {match.scores?.length ? <ul>{match.scores.map((score, index) => <li key={`${score.inning || 'innings'}-${index}`}>{score.inning || `Innings ${index + 1}`}: {score.r ?? '—'}/{score.w ?? '—'} ({score.o ?? '—'} ov)</li>)}</ul> : <p className="muted">Score details are not currently available from the provider.</p>}
        <button onClick={() => setSelectedMatch(match.id)}>View provider scorecard</button>
        <NavLink className="text-button" to={`/scorecard?match=${encodeURIComponent(match.id)}`}>Open scorecard</NavLink>
        <small>Cricket Data API · Provider-supplied data</small>
      </article>
    )}</div>
    {selectedMatch && <div className="table-section">
      {providerScorecard.isLoading && <p className="loading">Loading provider scorecard…</p>}
      {providerScorecard.error && <p className="error-text">{(providerScorecard.error as Error).message}</p>}
      {providerScorecard.data && <><div className="section-heading"><div><span className="section-eyebrow">PROVIDER SCORECARD</span><h2>{providerScorecard.data.match.title}</h2></div></div>
        {Array.isArray(providerScorecard.data.scorecard) && providerScorecard.data.scorecard.length > 0
          ? providerScorecard.data.scorecard.map((innings: { inning?: string; batting?: { batsman?: string; name?: string; r?: number; b?: number; fours?: number; sixes?: number; sr?: number }[]; bowling?: { bowler?: string; name?: string; o?: number; m?: number; r?: number; w?: number; econ?: number }[]; totals?: {r?:number;w?:number;o?:number}; extras?: {r?:number}; fallOfWickets?: string[]}, index: number) =>
            <div key={`${innings.inning || 'innings'}-${index}`}>
              <h3>{innings.inning || `Innings ${index + 1}`}{innings.totals ? ` · ${innings.totals.r ?? '—'}/${innings.totals.w ?? '—'} (${innings.totals.o ?? '—'} ov)` : ''}</h3>
              {innings.batting?.length ? <div className="table-scroll"><table><thead><tr><th>Batter</th><th>R</th><th>B</th><th>4s</th><th>6s</th><th>SR</th></tr></thead><tbody>{innings.batting.map((row, i) => <tr key={`${row.batsman || row.name || 'batter'}-${i}`}><td>{row.batsman || row.name || '—'}</td><td>{row.r ?? '—'}</td><td>{row.b ?? '—'}</td><td>{row.fours ?? '—'}</td><td>{row.sixes ?? '—'}</td><td>{row.sr ?? '—'}</td></tr>)}</tbody></table></div> : <p className="muted">Batting figures are not provided for this innings.</p>}
              {innings.bowling?.length ? <div className="table-scroll"><table><thead><tr><th>Bowler</th><th>O</th><th>M</th><th>R</th><th>W</th><th>Eco</th></tr></thead><tbody>{innings.bowling.map((row, i) => <tr key={`${row.bowler || row.name || 'bowler'}-${i}`}><td>{row.bowler || row.name || '—'}</td><td>{row.o ?? '—'}</td><td>{row.m ?? '—'}</td><td>{row.r ?? '—'}</td><td>{row.w ?? '—'}</td><td>{row.econ ?? '—'}</td></tr>)}</tbody></table></div> : <p className="muted">Bowling figures are not provided for this innings.</p>}
              {innings.extras && <p>Extras: {innings.extras.r ?? '—'}</p>}
              {innings.fallOfWickets?.length ? <p>Fall of wickets: {innings.fallOfWickets.join(' · ')}</p> : null}
            </div>
          )
          : <p className="muted">The provider did not return a detailed scorecard for this match.</p>}
      </>}
    </div>}
  </section>
}

function BallStrip({ balls }: { balls: Ball[] }) {
  return <div className="ball-strip">{balls.slice(-6).map((ball) => (
    <motion.span key={ball.seq} initial={{ scale: .7, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
      className={ball.isWicket ? 'ball wicket' : ball.runs >= 4 ? 'ball boundary' : 'ball'}>
      {ball.isWicket ? 'W' : ball.isWide ? 'WD' : ball.isNoball ? 'NB' : ball.runs}
    </motion.span>
  ))}</div>
}

function Home() {
  const { data, isLoading, error } = useMatch()
  return <div className="page-grid">
    <div className="main-column">
      <ProviderMatchFeed />
      <section className="demo-match-section">
        <div className="section-heading"><div><span className="section-eyebrow">DEMO ONLY · SYNTHETIC SIMULATOR</span><h2>Sample scoreboard</h2></div></div>
        {isLoading && <p className="loading">Loading demo match…</p>}
        {error && <p className="error-text">Demo match unavailable: {(error as Error).message}</p>}
        {data && <>
          <ScoreCard state={data} />
          <section className="deliveries-section"><div className="section-heading"><div><span className="section-eyebrow">DEMO · THIS OVER</span><h2>Last six balls</h2></div><span className="live-label">SIMULATED BALLS</span></div><BallStrip balls={data.recent} /></section>
          <section className="commentary-section"><div className="commentary-label"><Zap size={15} /> DEMO MATCH NOTE</div><p>{data.commentary || 'Demo commentary will appear after the next simulated delivery.'}</p></section>
        </>}
      </section>
    </div>
    <aside className="right-column">
      {data && <section className="side-section"><div className="section-heading"><div><span className="section-eyebrow">DEMO MATCH</span><h2>In this innings</h2></div></div><dl className="match-facts"><div><dt>Batting</dt><dd>{data.innings?.battingTeam ?? '—'}</dd></div><div><dt>Bowling</dt><dd>{data.innings?.bowlingTeam ?? '—'}</dd></div><div><dt>Wickets down</dt><dd>{data.innings?.wickets ?? '—'}</dd></div><div><dt>Extras</dt><dd>{data.innings?.extras ?? '—'}</dd></div></dl></section>}
      <section className="side-section"><div className="section-heading"><div><span className="section-eyebrow">FOLLOW THE GAME</span><h2>More from BallByAI</h2></div></div><div className="quick-grid"><NavLink to="/predictions">Predictions <span>→</span></NavLink><NavLink to="/chat">Fan chat <span>→</span></NavLink><NavLink to="/ask">Ask the match <span>→</span></NavLink><NavLink to="/leaderboard">Leaderboard <span>→</span></NavLink></div></section>
    </aside>
  </div>
}

function ProviderMatchFeed() {
  const query = useQuery({
    queryKey: ['provider-matches', 'live'],
    queryFn: () => api('/api/cricket/matches?status=live'),
    staleTime: 10000,
    refetchInterval: 15000,
    retry: false,
  })
  const matches = (query.data?.matches || []) as ProviderMatch[]
  return <section className="table-section">
    <div className="section-heading"><div><span className="section-eyebrow">CRICKET DATA API</span><h2>Live matches</h2></div>
      {query.data?.updatedAt && <small>Updated {new Date(query.data.updatedAt).toLocaleTimeString()}</small>}
    </div>
    {query.isLoading && <p className="loading">Loading official live scores…</p>}
    {query.error && <p className="error-text">{(query.error as Error).message}</p>}
    {query.data?.stale && <p className="error-text">Provider is temporarily unavailable. Showing the last successful snapshot from {query.data.updatedAt ? new Date(query.data.updatedAt).toLocaleString() : 'an earlier update'}; it may be out of date.</p>}
    {!query.isLoading && !query.error && matches.length === 0 && <p className="muted">No live provider matches are currently available.</p>}
    {matches.map(match => <ProviderMatchItem key={match.id} match={match} />)}
    <NavLink to="/matches">All matches →</NavLink>
  </section>
}

function ProviderMatchItem({ match }: { match: ProviderMatch }) {
  const [liveUpdate, setLiveUpdate] = useState<ProviderMatch | null>(null)
  const current = liveUpdate?.id === match.id ? liveUpdate : match
  useEffect(() => {
    if (match.status !== 'live') return
    let active = true
    let socket: WebSocket | undefined
    let timer: number | undefined
    let reconnectDelay = 5000
    const connect = () => {
      if (!active) return
      socket = new WebSocket(`${API.replace(/^http/, 'ws')}/ws/cricket?matchId=${encodeURIComponent(match.id)}`)
      socket.onopen = () => { reconnectDelay = 5000 }
      socket.onmessage = event => {
        const message = JSON.parse(event.data)
        if (message.type === 'provider_match' && message.match?.id === match.id) setLiveUpdate(message.match)
      }
      socket.onclose = () => {
        if (active) {
          timer = window.setTimeout(connect, reconnectDelay)
          reconnectDelay = Math.min(reconnectDelay * 2, 60000)
        }
      }
    }
    connect()
    return () => {
      active = false
      if (timer) window.clearTimeout(timer)
      socket?.close()
    }
  }, [match.id, match.status])
  return <article className="side-section">
    <div className="section-heading"><div><span className="section-eyebrow"><span className="live-dot" /> LIVE · {current.format || 'MATCH'}</span><h3>{current.title}</h3></div></div>
    {current.scores.length > 0
      ? <ul>{current.scores.map((score, index) => <li key={`${score.inning || 'innings'}-${index}`}>{score.inning || `Innings ${index + 1}`}: {score.r ?? '—'}/{score.w ?? '—'} ({score.o ?? '—'} ov)</li>)}</ul>
      : <p className="muted">Provider has not supplied a score snapshot yet.</p>}
    <NavLink to={`/scorecard?match=${encodeURIComponent(match.id)}`}>View official scorecard →</NavLink>
  </article>
}

function ScorecardPage() {
  const [searchParams] = useSearchParams()
  const providerMatchId = searchParams.get('match')
  const { data, error, isLoading } = useQuery<MatchState>({
    queryKey: ['match', 'demo'],
    queryFn: () => api('/api/matches/demo'),
    refetchInterval: 3000,
    enabled: !providerMatchId,
  })
  const scorecard = useQuery({
    queryKey: ['scorecard', 'demo'],
    queryFn: () => api('/api/matches/demo/scorecard'),
    enabled: !providerMatchId,
  })
  const providerScorecard = useQuery({
    queryKey: ['provider-scorecard', providerMatchId],
    queryFn: () => api(`/api/cricket/matches/${encodeURIComponent(providerMatchId || '')}/scorecard`),
    enabled: Boolean(providerMatchId),
    retry: false,
  })
  if (providerMatchId && providerScorecard.isLoading) return <div className="loading">Loading official scorecard…</div>
  if (providerMatchId && providerScorecard.error) return <p className="error-state">{(providerScorecard.error as Error).message}</p>
  if (providerMatchId && providerScorecard.data) return <ProviderScorecard data={providerScorecard.data} />
  if (isLoading) return <div className="loading">Loading…</div>
  if (error || !data) return <p className="error-state">{error ? (error as Error).message : 'Match data is unavailable.'}</p>
  if (scorecard.isLoading) return <div className="loading">Loading scorecard…</div>
  if (scorecard.error) return <p className="error-state">{(scorecard.error as Error).message}</p>
  return <section className="page-content">
    <div className="page-heading"><span className="section-eyebrow">{scorecard.data.match.isDemo ? 'DEMO DATA' : 'MATCH DATA'}</span><h1>Scorecard</h1><p>{data.match.title} · {data.match.status}</p></div>
    <ScoreCard state={data} />
    {scorecard.data.innings.map((innings: { number: number; battingTeam: string; total: number; wickets: number; overs: string; runRate: number; extras: number; extrasBreakdown: {wides:number;noBalls:number;other:number}; complete: boolean; batters: { name: string; runs: number; balls: number; fours: number | null; sixes: number | null; strikeRate: number; out: boolean }[]; bowlers: { name: string; overs: string; maidens: number; runs: number | null; wickets: number | null; economy: number | null }[]; fallOfWickets: { wicket: number; score: number; over: number; batter: string }[]; partnerships: { wicket: number; runs: number; batters: string[]; current?: boolean }[]; statisticsCaveat: string }) =>
      <div className="table-section" key={innings.number}>
        <div className="section-heading"><div><span className="section-eyebrow">INNINGS {innings.number}</span><h2>{innings.battingTeam} · {innings.total}/{innings.wickets}</h2></div><span>{innings.overs} overs · RR {innings.runRate.toFixed(2)} · Extras {innings.extras} (WD {innings.extrasBreakdown.wides}, NB {innings.extrasBreakdown.noBalls}, other {innings.extrasBreakdown.other})</span></div>
        <h3>Batting</h3><div className="table-scroll"><table><thead><tr><th>Batter</th><th>Dismissal</th><th>R</th><th>B</th><th>4s*</th><th>6s*</th><th>SR</th></tr></thead><tbody>{innings.batters.map(row => <tr key={row.name}><td>{row.name}</td><td>{row.out ? 'Out' : 'Not out'}</td><td>{row.runs}</td><td>{row.balls}</td><td>{row.fours ?? '—'}</td><td>{row.sixes ?? '—'}</td><td>{row.strikeRate.toFixed(2)}</td></tr>)}</tbody></table></div>
        <h3>Bowling</h3><div className="table-scroll"><table><thead><tr><th>Bowler</th><th>O</th><th>M</th><th>R</th><th>W</th><th>Eco</th></tr></thead><tbody>{innings.bowlers.map(row => <tr key={row.name}><td>{row.name}</td><td>{row.overs}</td><td>{row.maidens}</td><td>{row.runs ?? '—'}</td><td>{row.wickets ?? '—'}</td><td>{row.economy?.toFixed(2) ?? '—'}</td></tr>)}</tbody></table></div>
        <h3>Fall of wickets</h3><p>{innings.fallOfWickets.length ? innings.fallOfWickets.map(row => `${row.score}-${row.wicket} (${row.batter}, ${row.over.toFixed(1)} ov)`).join(' · ') : 'None recorded'}</p>
        <h3>Partnerships</h3><ul>{innings.partnerships.map(row => <li key={`${row.wicket}-${row.runs}`}>{row.current ? 'Current' : `Wicket ${row.wicket}`}: {row.runs} runs ({row.batters.join(' & ') || 'No batter data'})</li>)}</ul>
        <small>{innings.statisticsCaveat}</small>
      </div>
    )}
    <div className="table-section"><div className="section-heading"><div><span className="section-eyebrow">DELIVERY LOG</span><h2>Recent balls</h2></div></div><div className="table-scroll"><table><thead><tr><th>Over</th><th>Batter</th><th>Bowler</th><th>Runs</th><th>Outcome</th></tr></thead><tbody>{[...data.recent].reverse().map(b => <tr key={b.seq}><td>{b.over}.{b.ball}</td><td>{b.batsman || '—'}</td><td>{b.bowler || '—'}</td><td className={b.isWicket ? 'wicket-text' : ''}>{b.isWicket ? 'W' : b.runs}</td><td>{b.text}</td></tr>)}</tbody></table></div></div>
  </section>
}

function ProviderScorecard({ data }: { data: { match: ProviderMatch; scorecard: { inning?: string; batting?: { batsman?: string; name?: string; r?: number; b?: number; fours?: number; sixes?: number; sr?: number }[]; bowling?: { bowler?: string; name?: string; o?: number; m?: number; r?: number; w?: number; econ?: number }[]; totals?: {r?:number;w?:number;o?:number}; extras?: {r?:number}; fallOfWickets?: string[] }[]; score?: { inning?: string; r?: number; w?: number; o?: number }[]; source: string; fetchedAt?: string; available?: boolean; detail?: string; ballByBallAvailable?: boolean } }) {
  return <section className="page-content">
    <div className="page-heading"><span className="section-eyebrow">OFFICIAL PROVIDER DATA · {data.match.status.toUpperCase()}</span><h1>{data.match.title}</h1>
      <p>{data.match.teams.join(' vs ')}{data.match.venue ? ` · ${data.match.venue}` : ''}</p>
      {data.match.date && <small>Match date: {data.match.date}</small>}
      {data.fetchedAt && <small>Fetched {new Date(data.fetchedAt).toLocaleTimeString()}</small>}
    </div>
    {data.detail && <p className="muted">{data.detail}</p>}
    {data.score?.length ? <ul>{data.score.map((score, index) => <li key={`${score.inning || 'innings'}-${index}`}>{score.inning || `Innings ${index + 1}`}: {score.r ?? '—'}/{score.w ?? '—'} ({score.o ?? '—'} ov)</li>)}</ul> : null}
    {!data.ballByBallAvailable && <p className="muted">Ball-by-ball detail is not included in this provider response.</p>}
    {data.scorecard.length ? data.scorecard.map((innings, index) => <div className="table-section" key={`${innings.inning || 'innings'}-${index}`}>
      <h2>{innings.inning || `Innings ${index + 1}`}{innings.totals ? ` · ${innings.totals.r ?? '—'}/${innings.totals.w ?? '—'} (${innings.totals.o ?? '—'} ov)` : ''}</h2>
      {innings.batting?.length ? <div className="table-scroll"><table><thead><tr><th>Batter</th><th>R</th><th>B</th><th>4s</th><th>6s</th><th>SR</th></tr></thead><tbody>{innings.batting.map((row, i) => <tr key={`${row.batsman || row.name || 'batter'}-${i}`}><td>{row.batsman || row.name || '—'}</td><td>{row.r ?? '—'}</td><td>{row.b ?? '—'}</td><td>{row.fours ?? '—'}</td><td>{row.sixes ?? '—'}</td><td>{row.sr ?? '—'}</td></tr>)}</tbody></table></div> : <p className="muted">Provider batting figures unavailable.</p>}
      {innings.bowling?.length ? <div className="table-scroll"><table><thead><tr><th>Bowler</th><th>O</th><th>M</th><th>R</th><th>W</th><th>Eco</th></tr></thead><tbody>{innings.bowling.map((row, i) => <tr key={`${row.bowler || row.name || 'bowler'}-${i}`}><td>{row.bowler || row.name || '—'}</td><td>{row.o ?? '—'}</td><td>{row.m ?? '—'}</td><td>{row.r ?? '—'}</td><td>{row.w ?? '—'}</td><td>{row.econ ?? '—'}</td></tr>)}</tbody></table></div> : <p className="muted">Provider bowling figures unavailable.</p>}
      {innings.extras && <p>Extras: {innings.extras.r ?? '—'}</p>}
      {innings.fallOfWickets?.length ? <p>Fall of wickets: {innings.fallOfWickets.join(' · ')}</p> : null}
    </div>) : <p className="muted">The provider did not return a detailed scorecard for this match.</p>}
    <small>Source: {data.source}</small>
  </section>
}

function PredictionsPage() {
  const [bucket, setBucket] = useState('6-10')
  const [providerMatchId, setProviderMatchId] = useState('demo')
  const [insight, setInsight] = useState('')
  const [insightError, setInsightError] = useState('')
  const [insightLoading, setInsightLoading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const queryClient = useQueryClient()
  const { data, error, isLoading } = useMatch()
  const providerMatches = useQuery({
    queryKey: ['provider-matches', 'live'],
    queryFn: () => api('/api/cricket/matches?status=live'),
    staleTime: 10000,
    refetchInterval: 15000,
    retry: false,
  })
  const [message, setMessage] = useState('')
  if (isLoading) return <div className="loading">Loading…</div>
  if (error || !data) return <p className="error-state">{error ? (error as Error).message : 'Match data is unavailable.'}</p>
  const over = Math.floor(data?.innings?.overs ?? 0) + 1
  const submit = async () => {
    setSubmitting(true)
    setMessage('')
    try {
      await api('/api/matches/demo/predictions', { method: 'POST', body: JSON.stringify({ innings: data?.innings?.number ?? 1, over, bucket }) })
      setMessage('Prediction submitted')
    } catch (e) {
      const errorMessage = (e as Error).message
      if (errorMessage.includes('Predictions can only be submitted') || errorMessage.includes('current innings')) {
        setMessage('The match advanced before your prediction was accepted. Updating the current over; please try again.')
        await queryClient.invalidateQueries({ queryKey: ['match', 'demo'] })
      } else {
        setMessage(errorMessage)
      }
    } finally {
      setSubmitting(false)
    }
  }
  const getInsight = async () => {
    setInsightLoading(true)
    setInsightError('')
    try {
      const result = await api(`/api/matches/${encodeURIComponent(providerMatchId)}/prediction-insight`, { method: 'POST' })
      setInsight(`${result.text}\n\nSource: ${result.contextSource}. AI-generated outlook, not an outcome guarantee.`)
    } catch (e) {
      setInsightError((e as Error).message)
    } finally {
      setInsightLoading(false)
    }
  }
  return <section className="panel narrow"><h1>Next-over prediction</h1>
    <p>Fan scoring remains tied to the synthetic DEMO match until provider ball-by-ball data can settle predictions.</p>
    <p>DEMO · Choose the runs India will score in over {over}.</p><label>Locked over<strong>{over}</strong></label><div className="bucket-grid">{['0-5','6-10','11+'].map(value => <button key={value} className={bucket === value ? 'selected' : ''} onClick={() => setBucket(value)}>{value} runs</button>)}</div><button className="primary" onClick={submit} disabled={submitting}>{submitting ? 'Submitting…' : 'Submit DEMO prediction'}</button>{message && <p className="feedback" role="status">{message}</p>}
    <hr />
    <h2>AI match outlook</h2>
    <label htmlFor="prediction-match">Match statistics context</label>
    <select id="prediction-match" className="field" value={providerMatchId} onChange={event => setProviderMatchId(event.target.value)}>
      <option value="demo">Synthetic DEMO match</option>
      {(providerMatches.data?.matches || []).map((match: ProviderMatch) => <option key={match.id} value={match.id}>{match.title} · Cricket Data API</option>)}
    </select>
    <button onClick={() => void getInsight()} disabled={insightLoading}>{insightLoading ? 'Generating…' : 'Generate AI outlook'}</button>
    {insightError && <p className="error-text">{insightError}</p>}
    {insight && <div className="answer"><strong>Google Gemini · {providerMatchId === 'demo' ? 'synthetic demo data' : 'Cricket Data API statistics'}</strong><p>{insight}</p></div>}
  </section>
}

function LeaderboardPage() {
  const { data, error } = useQuery({ queryKey: ['leaderboard'], queryFn: () => api('/api/matches/demo/leaderboard') })
  return <section className="panel narrow"><h1>Leaderboard</h1>{error ? <p>Sign in to start earning points.</p> : (data?.leaderboard?.length ? data.leaderboard.map((row: any, i: number) => <div className="leader-row" key={row.userId}><span>#{i + 1}</span><strong>{row.name}</strong><b>{row.points} pts</b></div>) : <p>No predictions scored yet.</p>)}</section>
}

function ChatPage() {
  const [text, setText] = useState('')
  const [messages, setMessages] = useState<{id:number;name:string;text:string;timestamp:string}[]>([])
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    let socket: WebSocket | undefined
    let reconnect: number | undefined
    const load = async () => {
      try {
        const data = await api('/api/matches/demo/chat')
        if (active) setMessages(data.messages || [])
      } catch (e) {
        if (active) setError((e as Error).message)
      }
    }
    const connect = () => {
      if (!active) return
      socket = new WebSocket(`${API.replace(/^http/, 'ws')}/ws?matchId=demo&since=${Number(sessionStorage.getItem('ballbyai_last_seq') || 0)}`)
      socket.onmessage = event => {
        const payload = JSON.parse(event.data)
        if (payload.type !== 'chat') return
        setMessages(current => current.some(message => message.id === payload.message.id) ? current : [...current, payload.message].slice(-50))
      }
      socket.onclose = () => { if (active) reconnect = window.setTimeout(connect, 1500) }
    }
    load()
    connect()
    const timer = window.setInterval(load, 15000)
    return () => {
      active = false
      window.clearInterval(timer)
      if (reconnect) window.clearTimeout(reconnect)
      socket?.close()
    }
  }, [])
  const send = async () => {
    try { const message = await api('/api/matches/demo/chat', { method: 'POST', body: JSON.stringify({ text }) }); setMessages(v => v.some(item => item.id === message.id) ? v : [...v, message].slice(-50)); setText(''); setError('') }
    catch (e) { setError((e as Error).message) }
  }
  return <section className="panel narrow"><h1>Fan chat</h1><div className="chat-box">{messages.length ? messages.map(m => <div className="chat-message" key={m.id}><strong>{m.name}</strong><p>{m.text}</p></div>) : <p className="muted">Be the first to send a match message.</p>}</div><div className="chat-input"><input aria-label="Chat message" value={text} maxLength={500} onChange={e => setText(e.target.value)} placeholder="Great shot!" /><button onClick={send}>Send</button></div>{error && <p className="error-text">{error}</p>}</section>
}

function AskPage() {
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState('')
  const [mode, setMode] = useState('')
  const [source, setSource] = useState('')
  const [matchId, setMatchId] = useState('demo')
  const [pending, setPending] = useState(false)
  const matches = useQuery({ queryKey: ['provider-matches', 'all'], queryFn: () => api('/api/cricket/matches'), staleTime: 10000, retry: false })
  const ask = async () => {
    setPending(true)
    try { const data = await api(`/api/matches/${encodeURIComponent(matchId)}/ask`, { method: 'POST', body: JSON.stringify({ question }) }); setAnswer(data.answer); setMode(data.mode === 'ai' ? 'AI-generated response' : 'Rule-based answer'); setSource(data.contextSource || data.source) }
    catch (e) { setAnswer((e as Error).message); setMode(''); setSource('') }
    finally { setPending(false) }
  }
  return <section className="panel narrow"><h1>Ask the Match</h1><p>Answers use actual match statistics when available. Gemini responses are labelled; rule-based demo answers are not AI-generated.</p>
    <label htmlFor="ask-match">Match</label><select id="ask-match" className="field" value={matchId} onChange={e => setMatchId(e.target.value)}><option value="demo">Synthetic DEMO match</option>{(matches.data?.matches || []).map((match: ProviderMatch) => <option key={match.id} value={match.id}>{match.title} · Cricket Data API</option>)}</select>
    <div className="chat-input"><input value={question} onChange={e => setQuestion(e.target.value)} placeholder="Who is the top scorer?" /><button onClick={() => void ask()} disabled={pending || !question.trim()}>{pending ? 'Asking…' : 'Ask'}</button></div>{answer && <div className="answer"><strong>{mode || 'BallByAI'}{source ? ` · ${source}` : ''}</strong><p>{answer}</p></div>}</section>
}

function AdminPage() {
  const queryClient = useQueryClient()
  const [operationError, setOperationError] = useState('')
  const overview = useQuery({ queryKey: ['admin-overview'], queryFn: () => api('/api/admin/overview'), retry: false })
  const users = useQuery({ queryKey: ['admin-users'], queryFn: () => api('/api/admin/users'), retry: false })
  const matches = useQuery({ queryKey: ['admin-matches'], queryFn: () => api('/api/admin/matches'), retry: false })
  const chat = useQuery({ queryKey: ['admin-chat'], queryFn: () => api('/api/admin/chat'), retry: false })
  const predictions = useQuery({ queryKey: ['admin-predictions'], queryFn: () => api('/api/admin/predictions'), retry: false })
  const audit = useQuery({ queryKey: ['admin-audit'], queryFn: () => api('/api/admin/audit-logs'), retry: false })
  const setRole = async (id: string, role: 'fan' | 'admin') => {
    if (!window.confirm(`Confirm ${role === 'admin' ? 'promoting this user to administrator' : 'removing administrator access'}?`)) return
    setOperationError('')
    try {
      await api(`/api/admin/users/${id}/role`, { method: 'PATCH', body: JSON.stringify({ role }) })
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['admin-users'] }),
        queryClient.invalidateQueries({ queryKey: ['admin-audit'] }),
      ])
    } catch (error) {
      setOperationError((error as Error).message)
    }
  }
  const setUserActive = async (id: string, isActive: boolean) => {
    if (!window.confirm(`Confirm ${isActive ? 'reactivating' : 'deactivating'} this account?`)) return
    setOperationError('')
    try {
      await api(`/api/admin/users/${id}/status`, { method: 'PATCH', body: JSON.stringify({ is_active: isActive }) })
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['admin-users'] }),
        queryClient.invalidateQueries({ queryKey: ['admin-audit'] }),
      ])
    } catch (error) {
      setOperationError((error as Error).message)
    }
  }
  const removeMessage = async (id: number) => {
    if (!window.confirm('Delete this chat message? This action cannot be undone.')) return
    setOperationError('')
    try {
      await api(`/api/admin/chat/${id}`, { method: 'DELETE' })
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['admin-chat'] }),
        queryClient.invalidateQueries({ queryKey: ['admin-overview'] }),
        queryClient.invalidateQueries({ queryKey: ['admin-audit'] }),
      ])
    } catch (error) {
      setOperationError((error as Error).message)
    }
  }
  if (overview.error) return <section className="panel narrow"><h1>Administration</h1><p className="error-text">{(overview.error as Error).message}</p></section>
  if (overview.isLoading) return <div className="loading">Loading administration…</div>
  const counts = overview.data
  return <section className="page-content"><div className="page-heading"><span className="section-eyebrow">RESTRICTED ACCESS</span><h1>Administration</h1></div>
    {operationError && <p className="error-text" role="alert">{operationError}</p>}
    <div className="quick-grid">{Object.entries(counts).map(([label, count]) => <div className="side-section" key={label}><span>{label}</span><strong>{String(count)}</strong></div>)}</div>
    {users.error && <p className="error-text">Unable to load users: {(users.error as Error).message}</p>}
    <div className="table-section"><h2>User management</h2><div className="table-scroll"><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Account</th><th>Actions</th></tr></thead><tbody>{(users.data?.users || []).map((user: {id:string;name:string;email:string;role:string;isActive:boolean}) => <tr key={user.id}><td>{user.name}</td><td>{user.email}</td><td>{user.role}</td><td>{user.isActive ? 'Active' : 'Deactivated'}</td><td><button onClick={() => void setRole(user.id, user.role === 'admin' ? 'fan' : 'admin')}>{user.role === 'admin' ? 'Demote' : 'Promote'}</button>{' '}<button onClick={() => void setUserActive(user.id, !user.isActive)}>{user.isActive ? 'Deactivate' : 'Reactivate'}</button></td></tr>)}</tbody></table></div></div>
    {matches.error && <p className="error-text">Unable to load matches: {(matches.error as Error).message}</p>}
    <div className="table-section"><h2>Match management</h2><p className="muted">Provider matches are read-only here. Only locally managed matches appear in this list.</p><div className="table-scroll"><table><thead><tr><th>Match</th><th>Status</th><th>Format</th><th>Source</th></tr></thead><tbody>{(matches.data?.matches || []).map((match: {id:string;title:string;status:string;format:string;isDemo:boolean}) => <tr key={match.id}><td>{match.title}</td><td>{match.status}</td><td>{match.format}</td><td>{match.isDemo ? 'DEMO' : 'Local match'}</td></tr>)}</tbody></table></div></div>
    {predictions.error && <p className="error-text">Unable to load predictions: {(predictions.error as Error).message}</p>}
    <div className="table-section"><h2>Prediction monitoring</h2><div className="table-scroll"><table><thead><tr><th>Match</th><th>User</th><th>Innings</th><th>Over</th><th>Pick</th><th>Points</th></tr></thead><tbody>{(predictions.data?.predictions || []).map((item: {id:number;matchId:string;userId:string;innings:number;over:number;bucket:string;points:number|null}) => <tr key={item.id}><td>{item.matchId}</td><td>{item.userId}</td><td>{item.innings}</td><td>{item.over}</td><td>{item.bucket}</td><td>{item.points ?? 'Pending'}</td></tr>)}</tbody></table></div></div>
    {chat.error && <p className="error-text">Unable to load chat messages: {(chat.error as Error).message}</p>}
    <div className="table-section"><h2>Chat moderation</h2><div className="table-scroll"><table><thead><tr><th>Match</th><th>Fan</th><th>Message</th><th>Action</th></tr></thead><tbody>{(chat.data?.messages || []).map((message: {id:number;matchId:string;name:string;text:string}) => <tr key={message.id}><td>{message.matchId}</td><td>{message.name}</td><td>{message.text}</td><td><button onClick={() => void removeMessage(message.id)}>Delete</button></td></tr>)}</tbody></table></div></div>
    {audit.error && <p className="error-text">Unable to load audit events: {(audit.error as Error).message}</p>}
    <div className="table-section"><h2>Recent administrative audit events</h2>{(audit.data?.auditLogs || []).map((event: {id:number;action:string;entityType:string;entityId:string;createdAt:string}) => <p key={event.id}>{event.createdAt} · {event.action} · {event.entityType} {event.entityId}</p>)}</div>
  </section>
}

function AuthPage() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [mode, setMode] = useState<'login' | 'signup'>('login')
  const [message, setMessage] = useState('')
  const [signedIn, setSignedIn] = useState(false)
  const [checkingSession, setCheckingSession] = useState(true)
  useEffect(() => {
    const expireSession = () => {
      setSignedIn(false)
      setPassword('')
    }
    window.addEventListener('ballbyai:auth-expired', expireSession)
    let active = true
    void api('/api/auth/me').then(() => {
      if (active) setSignedIn(true)
    }).catch(() => {
      if (active) setSignedIn(false)
    }).finally(() => {
      if (active) setCheckingSession(false)
    })
    return () => {
      active = false
      window.removeEventListener('ballbyai:auth-expired', expireSession)
    }
  }, [])
  const logout = async () => {
    let status = 'Signed out on this device'
    try {
      await api('/api/auth/logout', { method: 'POST' })
      status = 'Signed out; session revoked'
    } catch (error) {
      status = `Signed out locally; server revocation failed: ${(error as Error).message}`
    } finally {
      localStorage.removeItem('ballbyai_token')
      setSignedIn(false)
      setPassword('')
      setMessage(status)
    }
  }
  const submit = async () => {
    try { const data = await api(`/api/auth/${mode}`, { method: 'POST', body: JSON.stringify(mode === 'signup' ? { email, password, name } : { email, password }) }); setSignedIn(true); setPassword(''); setMessage(`Signed in as ${data.user.name}`) }
    catch (e) { setMessage((e as Error).message) }
  }
  if (checkingSession) return <div className="loading">Checking session…</div>
  return <section className="panel narrow"><h1>{signedIn ? 'Your profile' : mode === 'login' ? 'Welcome back' : 'Join BallByAI'}</h1>{signedIn ? <><p>You are signed in to BallByAI.</p><button className="primary" onClick={() => void logout()}>Log out</button></> : <>{mode === 'signup' && <input className="field" placeholder="Name" value={name} onChange={e => setName(e.target.value)} />}<input className="field" type="email" placeholder="Email" value={email} onChange={e => setEmail(e.target.value)} /><input className="field" type="password" placeholder="Password" value={password} onChange={e => setPassword(e.target.value)} /><button className="primary" onClick={submit}>{mode === 'login' ? 'Log in' : 'Create account'}</button><button className="text-button" onClick={() => setMode(mode === 'login' ? 'signup' : 'login')}>{mode === 'login' ? 'Create an account' : 'Use existing account'}</button></>}{message && <p className="feedback">{message}</p>}</section>
}

function AuthGuard({ children }: { children: ReactNode }) {
  const [signedIn, setSignedIn] = useState(false)
  const [checkingSession, setCheckingSession] = useState(true)
  useEffect(() => {
    const expireSession = () => setSignedIn(false)
    window.addEventListener('ballbyai:auth-expired', expireSession)
    let active = true
    void api('/api/auth/me').then(() => {
      if (active) setSignedIn(true)
    }).catch(() => {
      if (active) setSignedIn(false)
    }).finally(() => {
      if (active) setCheckingSession(false)
    })
    return () => {
      active = false
      window.removeEventListener('ballbyai:auth-expired', expireSession)
    }
  }, [])
  if (checkingSession) return <div className="loading">Checking session…</div>
  return signedIn ? children : <Navigate to="/profile" replace />
}

function AppShell() {
  const lastSeq = useRef(0)
  useEffect(() => {
    let socket: WebSocket | undefined
    let reconnectTimer: number | undefined
    let active = true
    const heartbeat = window.setInterval(() => {
      if (socket?.readyState === WebSocket.OPEN) socket.send('ping')
    }, 25000)
    const connect = async () => {
      if (!active) return
      try {
        const state = await api('/api/matches/demo') as MatchState
        if (state.match.status !== 'live') return
        const savedSeq = Number(sessionStorage.getItem('ballbyai_last_seq') || 0)
        lastSeq.current = Math.min(savedSeq || (state.latestSeq ?? 0), state.latestSeq ?? savedSeq)
      } catch {
        reconnectTimer = window.setTimeout(connect, 3000)
        return
      }
      if (!active) return
      const wsHost = API.replace(/^http/, 'ws')
      socket = new WebSocket(`${wsHost}/ws?matchId=demo&since=${lastSeq.current}`)
      socket.onmessage = async (event) => {
        const payload = JSON.parse(event.data)
        if (payload.type !== 'ball') return
        if (payload.seq <= lastSeq.current) return
        if (payload.seq !== lastSeq.current + 1) {
          try {
            const replay = await api(`/api/matches/demo/balls?since=${lastSeq.current}`)
            for (const ball of replay.balls as { seq: number }[]) {
              if (ball.seq !== lastSeq.current + 1) break
              lastSeq.current = ball.seq
            }
            if (payload.seq === lastSeq.current + 1) lastSeq.current = payload.seq
            sessionStorage.setItem('ballbyai_last_seq', String(lastSeq.current))
            if (payload.seq > lastSeq.current) socket?.close()
          } catch {
            socket?.close()
          }
          queryClient.invalidateQueries({ queryKey: ['match', 'demo'] })
          return
        }
        lastSeq.current = payload.seq
        sessionStorage.setItem('ballbyai_last_seq', String(lastSeq.current))
        queryClient.invalidateQueries({ queryKey: ['match', 'demo'] })
      }
      socket.onclose = () => {
        if (active) reconnectTimer = window.setTimeout(connect, 1500)
      }
    }
    void connect()
    return () => {
      active = false
      window.clearInterval(heartbeat)
      if (reconnectTimer) window.clearTimeout(reconnectTimer)
      socket?.close()
    }
  }, [])
  return <div className="app-shell"><header className="site-header"><Nav /><div className="header-status"><span className="status-beacon" /> CRICKET CENTRE <span className="header-divider" /><NavLink className="profile" to="/profile"><UserRound size={16} /> Profile</NavLink></div></header><main><div className="content-topline"><span>THE MATCH CENTRE</span><span>CRICKET, MADE CLEAR.</span></div><Routes><Route path="/" element={<Home />} /><Route path="/matches" element={<MatchesPage />} /><Route path="/scorecard" element={<ScorecardPage />} /><Route path="/predictions" element={<AuthGuard><PredictionsPage /></AuthGuard>} /><Route path="/leaderboard" element={<LeaderboardPage />} /><Route path="/chat" element={<AuthGuard><ChatPage /></AuthGuard>} /><Route path="/ask" element={<AskPage />} /><Route path="/admin" element={<AuthGuard><AdminPage /></AuthGuard>} /><Route path="/profile" element={<AuthPage />} /><Route path="*" element={<Home />} /></Routes></main><footer className="site-footer"><span>BallByAI</span><span>Cricket Meets Intelligence.</span></footer></div>
}

export default function App() {
  useEffect(() => {
    localStorage.removeItem('ballbyai_token')
  }, [])
  return <QueryClientProvider client={queryClient}><BrowserRouter><AppShell /></BrowserRouter></QueryClientProvider>
}
