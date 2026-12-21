import { Bell } from 'lucide-react'
import { useState } from 'react'
import { playerName } from './Cricket'
import type { Match, MatchEvent } from '../types/cricket'

export function MatchAlerts({ match, events, clear }: {
  match: Match; events: MatchEvent[]; clear: () => void
}) {
  const [enabled, setEnabled] = useState(() => sessionStorage.getItem('krikbuzz.match-alerts') !== 'off')

  function toggle() {
    clear()
    sessionStorage.setItem('krikbuzz.match-alerts', enabled ? 'off' : 'on')
    setEnabled(!enabled)
  }

  return <section className="match-alerts" aria-label="Live match alerts">
    <div className="match-alert-controls">
      <button type="button" className="button button-outline" aria-pressed={enabled} onClick={toggle}>
        <Bell size={16} aria-hidden="true" /> Live alerts
      </button>
      {enabled && events.length > 0 && <button className="button button-quiet" onClick={clear}>Clear alerts</button>}
    </div>
    <ul role="log" aria-label="Recent match alerts" className="match-alert-list">
      {enabled && events.map(event => <li key={event.sequence}>
        {event.dismissal && <span>Wicket · {playerName(match, event.dismissed_id)}</span>}
        {event.data.action === 'match_started' && <span>Match started</span>}
        {event.data.phase === 'innings_break' && <span>First innings complete</span>}
        {event.data.phase === 'completed' && <span>Match complete</span>}
      </li>)}
    </ul>
  </section>
}
