import { useEffect, useRef, useState } from 'react'
import { NexoraMascot, type MascotMood } from './NexoraMascot'

const ACTOR_WIDTH = 76
const ACTOR_HEIGHT = 103
const EDGE_PADDING = 28
const WALK_SPEED_PX_PER_SEC = 95

const QUIPS = [
  'Scouting fresh leads!',
  'Checking source evidence...',
  'Ready when you are!',
  'On the hunt for roles!',
  'Hi! Need a hand?',
]

type Point = { x: number; y: number }

function clampPosition(x: number, y: number): Point {
  const maxX = Math.max(EDGE_PADDING, window.innerWidth - ACTOR_WIDTH - EDGE_PADDING)
  const maxY = Math.max(EDGE_PADDING, window.innerHeight - ACTOR_HEIGHT - EDGE_PADDING)
  return {
    x: Math.min(Math.max(EDGE_PADDING, x), maxX),
    y: Math.min(Math.max(EDGE_PADDING, y), maxY),
  }
}

function randomWaypoint(current: Point): Point {
  const maxX = Math.max(EDGE_PADDING, window.innerWidth - ACTOR_WIDTH - EDGE_PADDING)
  const maxY = Math.max(EDGE_PADDING, window.innerHeight - ACTOR_HEIGHT - EDGE_PADDING)

  // Pick a target at least ~140px away when space allows so walks feel purposeful
  for (let attempt = 0; attempt < 5; attempt++) {
    const x = EDGE_PADDING + Math.random() * Math.max(1, maxX - EDGE_PADDING)
    const y = EDGE_PADDING + Math.random() * Math.max(1, maxY - EDGE_PADDING)
    if (Math.hypot(x - current.x, y - current.y) >= 140) {
      return { x, y }
    }
  }
  return {
    x: EDGE_PADDING + Math.random() * Math.max(1, maxX - EDGE_PADDING),
    y: EDGE_PADDING + Math.random() * Math.max(1, maxY - EDGE_PADDING),
  }
}

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return false
  }
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

type Props = {
  /** External mood signal (e.g., 'thinking' while discovery runs, 'happy' on finish). */
  moodOverride?: MascotMood
}

/**
 * Free-roaming Nex mascot that strolls across the viewport, pauses to look around
 * or wave, flips to face its walking direction, and reacts when clicked.
 */
export function RoamingMascot({ moodOverride }: Props) {
  const [reducedMotion, setReducedMotion] = useState(prefersReducedMotion)
  const [pos, setPos] = useState<Point>(() => {
    if (typeof window === 'undefined') return { x: 40, y: 40 }
    return clampPosition(window.innerWidth - ACTOR_WIDTH - 36, window.innerHeight - ACTOR_HEIGHT - 36)
  })
  const [facingLeft, setFacingLeft] = useState(false)
  const [durationMs, setDurationMs] = useState(0)
  const [roamMood, setRoamMood] = useState<MascotMood>('idle')
  const [quip, setQuip] = useState<string | null>(null)

  const posRef = useRef(pos)
  posRef.current = pos

  const timerRef = useRef<number | null>(null)
  const quipTimerRef = useRef<number | null>(null)

  // Track prefers-reduced-motion changes
  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)')
    const onChange = () => setReducedMotion(mq.matches)
    mq.addEventListener?.('change', onChange)
    return () => mq.removeEventListener?.('change', onChange)
  }, [])

  // Keep Nex inside the viewport when the window resizes
  useEffect(() => {
    const onResize = () => {
      setDurationMs(200)
      setPos((prev) => clampPosition(prev.x, prev.y))
    }
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  // Autonomous roam loop: walk -> pause (idle/waving/happy/thinking) -> walk
  useEffect(() => {
    if (reducedMotion) {
      setRoamMood('idle')
      setDurationMs(0)
      return
    }

    let cancelled = false

    const schedulePause = () => {
      if (cancelled) return
      const pauseMoods: MascotMood[] = ['idle', 'idle', 'waving', 'thinking', 'happy']
      const picked = pauseMoods[Math.floor(Math.random() * pauseMoods.length)]
      setRoamMood(picked)

      const pauseMs = 1800 + Math.random() * 2400
      timerRef.current = window.setTimeout(scheduleWalk, pauseMs)
    }

    const scheduleWalk = () => {
      if (cancelled) return
      const current = posRef.current
      const next = randomWaypoint(current)
      const dist = Math.hypot(next.x - current.x, next.y - current.y)
      const travelMs = Math.max(1200, Math.round((dist / WALK_SPEED_PX_PER_SEC) * 1000))

      setFacingLeft(next.x < current.x)
      setDurationMs(travelMs)
      setRoamMood('walking')
      setPos(next)

      timerRef.current = window.setTimeout(schedulePause, travelMs)
    }

    // Start first stroll shortly after mount
    timerRef.current = window.setTimeout(scheduleWalk, 1400)

    return () => {
      cancelled = true
      if (timerRef.current !== null) window.clearTimeout(timerRef.current)
      if (quipTimerRef.current !== null) window.clearTimeout(quipTimerRef.current)
    }
  }, [reducedMotion])

  const handleInteract = () => {
    const nextQuip = QUIPS[Math.floor(Math.random() * QUIPS.length)]
    setQuip(nextQuip)
    setRoamMood('happy')

    if (quipTimerRef.current !== null) window.clearTimeout(quipTimerRef.current)
    quipTimerRef.current = window.setTimeout(() => {
      setQuip(null)
    }, 2400)
  }

  // If external workflow is actively thinking/happy, reflect it unless currently walking
  const activeMood: MascotMood =
    moodOverride && moodOverride !== 'idle' && roamMood !== 'walking'
      ? moodOverride
      : roamMood

  return (
    <div
      className="roaming-mascot"
      style={{
        transform: `translate3d(${Math.round(pos.x)}px, ${Math.round(pos.y)}px, 0)`,
        transitionDuration: `${durationMs}ms`,
      }}
      onClick={handleInteract}
      title="Click Nex!"
      aria-hidden="true"
    >
      {quip && <div className="roaming-quip">{quip}</div>}
      <div className={`roaming-flip ${facingLeft ? 'is-flipped' : ''}`}>
        <NexoraMascot
          size="sm"
          mood={activeMood}
          style={{ width: ACTOR_WIDTH, height: ACTOR_HEIGHT }}
        />
      </div>
    </div>
  )
}

