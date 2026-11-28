import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import { NexoraMascot, type MascotMood } from './NexoraMascot'
import { subscribeMascotReaction, type MascotReaction } from './mascotEvents'

const ACTOR_WIDTH = 74
const ACTOR_HEIGHT = 98
const WALL_PADDING = 16
const FLOOR_PADDING = 14

// 2D Physics constants
const GRAVITY = 1550 // px/s^2 downward acceleration
const FLOOR_RESTITUTION = 0.38 // bounce elasticity on floor
const WALL_RESTITUTION = 0.65 // bounce elasticity on side/top walls
const GROUND_FRICTION = 7.5 // horizontal damping on ground when not walking
const AIR_DRAG = 0.35 // subtle air resistance
const WALK_SPEED = 135 // px/s target horizontal stroll speed
const JUMP_IMPULSE = -560 // px/s upward velocity on jump
const MAX_THROW_SPEED = 1100

const QUIPS = [
  'Wheee!',
  'Scouting fresh leads!',
  'Gravity check: passed!',
  'Ready to help!',
  'Let’s find something great!',
]

type PhysicsState = {
  x: number
  y: number
  vx: number
  vy: number
  grounded: boolean
  facingLeft: boolean
  squashX: number
  squashY: number
  action: 'idle' | 'walk'
  targetVx: number
  nextDecisionAt: number
  pauseMood: MascotMood
  reactionMood: MascotMood | null
  reactionUntil: number
}

function getBounds() {
  const w = typeof window !== 'undefined' ? window.innerWidth : 1024
  const h = typeof window !== 'undefined' ? window.innerHeight : 768
  return {
    minX: WALL_PADDING,
    maxX: Math.max(WALL_PADDING, w - ACTOR_WIDTH - WALL_PADDING),
    minY: WALL_PADDING,
    floorY: Math.max(WALL_PADDING, h - ACTOR_HEIGHT - FLOOR_PADDING),
  }
}

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return false
  }
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

function reactionForButtonText(label: string): MascotReaction | null {
  const text = label.trim().toLowerCase()
  if (!text) return null

  if (text.includes('run discovery') || text.includes('refresh live') || text.includes('searching')) {
    return { mood: 'thinking', quip: 'Scouting live sources…', jump: true, durationMs: 2600 }
  }
  if (text.includes('start a search') || text.includes('describe what')) {
    return { mood: 'waving', quip: 'Let’s find a great role!', jump: true, durationMs: 2200 }
  }
  if (text.includes('corroborated')) {
    return { mood: 'happy', quip: 'Verified leads only!', jump: true, durationMs: 2000 }
  }
  if (text.includes('needs review')) {
    return { mood: 'thinking', quip: 'Inspecting flagged roles…', durationMs: 2200 }
  }
  if (text.startsWith('all')) {
    return { mood: 'idle', quip: 'Showing all opportunities!', durationMs: 1800 }
  }
  if (text.includes('approve') || text.includes('submit') || text.includes('confirm')) {
    return { mood: 'happy', quip: 'Decision locked in!', jump: true, durationMs: 2500 }
  }
  if (text.includes('prepare') || text.includes('save') || text.includes('track')) {
    return { mood: 'happy', quip: 'Preparing your next step!', jump: true, durationMs: 2200 }
  }
  if (text.includes('dismiss')) {
    return { mood: 'waving', quip: 'Cleared!', durationMs: 1600 }
  }
  if (text.includes('view')) {
    return { mood: 'waving', quip: 'Opening details!', durationMs: 1600 }
  }
  return { mood: 'happy', jump: false, quip: 'On it!', durationMs: 1400 }
}

type Props = {
  /** External mood signal (e.g., 'thinking' while discovery runs, 'happy' on finish). */
  moodOverride?: MascotMood
}

/**
 * Single free-roaming cartoon Nex mascot driven by a 2D physics loop
 * that reacts to button clicks, navigation decisions, and workflow outcomes.
 */
export function RoamingMascot({ moodOverride }: Props) {
  const [reducedMotion, setReducedMotion] = useState(prefersReducedMotion)
  const [quip, setQuip] = useState<string | null>(null)
  const [renderState, setRenderState] = useState(() => {
    const b = getBounds()
    return {
      x: b.maxX - 20,
      y: b.floorY,
      facingLeft: true,
      squashX: 1,
      squashY: 1,
      mood: 'idle' as MascotMood,
    }
  })

  const physRef = useRef<PhysicsState>((() => {
    const b = getBounds()
    return {
      x: b.maxX - 20,
      y: b.floorY,
      vx: 0,
      vy: 0,
      grounded: true,
      facingLeft: true,
      squashX: 1,
      squashY: 1,
      action: 'idle',
      targetVx: 0,
      nextDecisionAt: 1200,
      pauseMood: 'idle',
      reactionMood: null,
      reactionUntil: 0,
    }
  })())

  const dragRef = useRef<{
    active: boolean
    pointerId: number | null
    offsetX: number
    offsetY: number
    startX: number
    startY: number
    moved: boolean
    lastX: number
    lastY: number
    lastTime: number
    throwVx: number
    throwVy: number
  }>({
    active: false,
    pointerId: null,
    offsetX: 0,
    offsetY: 0,
    startX: 0,
    startY: 0,
    moved: false,
    lastX: 0,
    lastY: 0,
    lastTime: 0,
    throwVx: 0,
    throwVy: 0,
  })

  const moodOverrideRef = useRef(moodOverride)
  moodOverrideRef.current = moodOverride
  const quipTimerRef = useRef<number | null>(null)

  const showQuip = (text: string, durationMs = 2200) => {
    setQuip(text)
    if (quipTimerRef.current !== null) window.clearTimeout(quipTimerRef.current)
    quipTimerRef.current = window.setTimeout(() => setQuip(null), durationMs)
  }

  const applyReaction = (reaction: MascotReaction) => {
    const p = physRef.current
    const dur = reaction.durationMs ?? 2200
    p.reactionMood = reaction.mood
    p.reactionUntil = performance.now() + dur
    p.action = 'idle'
    p.targetVx = 0
    p.nextDecisionAt = performance.now() + dur

    if (reaction.jump && !reducedMotion && p.grounded) {
      p.vy = JUMP_IMPULSE * 0.8
      p.grounded = false
      p.squashX = 0.85
      p.squashY = 1.18
    }
    if (reaction.quip) {
      showQuip(reaction.quip, dur)
    }
  }

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)')
    const onChange = () => setReducedMotion(mq.matches)
    mq.addEventListener?.('change', onChange)
    return () => mq.removeEventListener?.('change', onChange)
  }, [])

  // Subscribe to explicit decision/workflow reactions and global button clicks
  useEffect(() => {
    const unsubscribe = subscribeMascotReaction(applyReaction)

    const onDocumentClick = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null
      if (!target || target.closest('.roaming-mascot')) return

      const control = target.closest('button, a.button, [role="button"], nav a') as HTMLElement | null
      if (!control) return

      const label = control.getAttribute('aria-label') || control.textContent || ''
      const reaction = reactionForButtonText(label)
      if (reaction) {
        // Turn Nex toward the clicked button horizontally
        const rect = control.getBoundingClientRect()
        const buttonCenterX = rect.left + rect.width / 2
        physRef.current.facingLeft = buttonCenterX < physRef.current.x + ACTOR_WIDTH / 2
        applyReaction(reaction)
      }
    }

    document.addEventListener('click', onDocumentClick, true)
    return () => {
      unsubscribe()
      document.removeEventListener('click', onDocumentClick, true)
    }
  }, [reducedMotion])

  useEffect(() => {
    if (reducedMotion || typeof window === 'undefined') return

    let rafId = 0
    let lastTs = performance.now()

    const step = (now: number) => {
      const dt = Math.min(0.05, Math.max(0.001, (now - lastTs) / 1000))
      lastTs = now

      const p = physRef.current
      const bounds = getBounds()

      if (p.reactionMood && now >= p.reactionUntil) {
        p.reactionMood = null
      }

      if (!dragRef.current.active) {
        if (p.grounded && now >= p.nextDecisionAt) {
          const roll = Math.random()
          if (roll < 0.55) {
            const nearLeft = p.x < bounds.minX + 120
            const nearRight = p.x > bounds.maxX - 120
            const goLeft = nearRight ? true : nearLeft ? false : Math.random() < 0.5
            p.action = 'walk'
            p.targetVx = goLeft ? -WALK_SPEED : WALK_SPEED
            p.facingLeft = goLeft
            p.nextDecisionAt = now + 1400 + Math.random() * 2200

            if (Math.random() < 0.35) {
              p.vy = JUMP_IMPULSE * (0.75 + Math.random() * 0.25)
              p.grounded = false
              p.squashX = 0.86
              p.squashY = 1.16
            }
          } else if (roll < 0.72) {
            p.action = 'idle'
            p.targetVx = 0
            p.vy = JUMP_IMPULSE
            p.grounded = false
            p.squashX = 0.84
            p.squashY = 1.18
            p.pauseMood = 'happy'
            p.nextDecisionAt = now + 1600 + Math.random() * 1400
          } else {
            p.action = 'idle'
            p.targetVx = 0
            const moods: MascotMood[] = ['idle', 'waving', 'thinking', 'happy']
            p.pauseMood = moods[Math.floor(Math.random() * moods.length)]
            p.nextDecisionAt = now + 1800 + Math.random() * 2200
          }
        }

        if (p.grounded) {
          if (p.action === 'walk') {
            p.vx += (p.targetVx - p.vx) * Math.min(1, 10 * dt)
          } else {
            p.vx *= Math.max(0, 1 - GROUND_FRICTION * dt)
            if (Math.abs(p.vx) < 2) p.vx = 0
          }
        } else {
          p.vx *= Math.max(0, 1 - AIR_DRAG * dt)
          if (p.action === 'walk') {
            p.vx += (p.targetVx - p.vx) * Math.min(1, 2.5 * dt)
          }
        }

        p.vy += GRAVITY * dt
        p.x += p.vx * dt
        p.y += p.vy * dt

        if (p.x <= bounds.minX) {
          p.x = bounds.minX
          p.vx = Math.abs(p.vx) * WALL_RESTITUTION
          if (p.action === 'walk') {
            p.targetVx = WALK_SPEED
            p.facingLeft = false
          }
        } else if (p.x >= bounds.maxX) {
          p.x = bounds.maxX
          p.vx = -Math.abs(p.vx) * WALL_RESTITUTION
          if (p.action === 'walk') {
            p.targetVx = -WALK_SPEED
            p.facingLeft = true
          }
        }

        if (p.y <= bounds.minY) {
          p.y = bounds.minY
          p.vy = Math.abs(p.vy) * WALL_RESTITUTION
        }

        if (p.y >= bounds.floorY) {
          p.y = bounds.floorY
          const impactVy = Math.abs(p.vy)
          if (impactVy > 130) {
            p.vy = -impactVy * FLOOR_RESTITUTION
            p.grounded = false
            const squashAmt = Math.min(0.28, impactVy / 2200)
            p.squashX = 1 + squashAmt
            p.squashY = 1 - squashAmt
          } else {
            if (!p.grounded && impactVy > 40) {
              p.squashX = 1.12
              p.squashY = 0.88
            }
            p.vy = 0
            p.grounded = true
          }
        } else {
          p.grounded = false
        }

        if (Math.abs(p.vx) > 15) {
          p.facingLeft = p.vx < 0
        }
      }

      p.squashX += (1 - p.squashX) * Math.min(1, 12 * dt)
      p.squashY += (1 - p.squashY) * Math.min(1, 12 * dt)

      let mood: MascotMood = p.pauseMood
      if (!p.grounded) {
        mood = 'airborne'
      } else if (p.reactionMood) {
        mood = p.reactionMood
      } else if (Math.abs(p.vx) > 22) {
        mood = 'walking'
      } else if (moodOverrideRef.current && moodOverrideRef.current !== 'idle') {
        mood = moodOverrideRef.current
      }

      setRenderState({
        x: p.x,
        y: p.y,
        facingLeft: p.facingLeft,
        squashX: p.squashX,
        squashY: p.squashY,
        mood,
      })

      rafId = window.requestAnimationFrame(step)
    }

    rafId = window.requestAnimationFrame(step)
    return () => {
      window.cancelAnimationFrame(rafId)
      if (quipTimerRef.current !== null) window.clearTimeout(quipTimerRef.current)
    }
  }, [reducedMotion])

  const handlePointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (reducedMotion) return
    e.currentTarget.setPointerCapture(e.pointerId)
    const p = physRef.current
    const now = performance.now()
    dragRef.current = {
      active: true,
      pointerId: e.pointerId,
      offsetX: e.clientX - p.x,
      offsetY: e.clientY - p.y,
      startX: e.clientX,
      startY: e.clientY,
      moved: false,
      lastX: e.clientX,
      lastY: e.clientY,
      lastTime: now,
      throwVx: 0,
      throwVy: 0,
    }
    p.vx = 0
    p.vy = 0
    p.grounded = false
  }

  const handlePointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    const d = dragRef.current
    if (!d.active || d.pointerId !== e.pointerId) return
    const now = performance.now()
    const dt = Math.max(0.008, (now - d.lastTime) / 1000)

    if (Math.hypot(e.clientX - d.startX, e.clientY - d.startY) > 6) {
      d.moved = true
    }

    const bounds = getBounds()
    const nextX = Math.min(Math.max(bounds.minX, e.clientX - d.offsetX), bounds.maxX)
    const nextY = Math.min(Math.max(bounds.minY, e.clientY - d.offsetY), bounds.floorY)

    d.throwVx = Math.max(-MAX_THROW_SPEED, Math.min(MAX_THROW_SPEED, (e.clientX - d.lastX) / dt))
    d.throwVy = Math.max(-MAX_THROW_SPEED, Math.min(MAX_THROW_SPEED, (e.clientY - d.lastY) / dt))
    d.lastX = e.clientX
    d.lastY = e.clientY
    d.lastTime = now

    const p = physRef.current
    p.x = nextX
    p.y = nextY
    if (Math.abs(d.throwVx) > 20) {
      p.facingLeft = d.throwVx < 0
    }
  }

  const handlePointerUp = (e: ReactPointerEvent<HTMLDivElement>) => {
    const d = dragRef.current
    if (!d.active || d.pointerId !== e.pointerId) return
    d.active = false
    d.pointerId = null
    const p = physRef.current

    if (!d.moved) {
      p.vy = JUMP_IMPULSE * 1.05
      p.vx = (Math.random() - 0.5) * 220
      p.grounded = false
      p.squashX = 0.82
      p.squashY = 1.2
      showQuip(QUIPS[Math.floor(Math.random() * QUIPS.length)])
    } else {
      p.vx = d.throwVx
      p.vy = d.throwVy
      p.grounded = false
    }
  }

  return (
    <div
      className="roaming-mascot"
      style={{
        transform: `translate3d(${Math.round(renderState.x)}px, ${Math.round(renderState.y)}px, 0)`,
      }}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerUp}
      title="Click or drag & toss Nex!"
      aria-hidden="true"
    >
      {quip && <div className="roaming-quip">{quip}</div>}
      <div
        className="roaming-squash"
        style={{ transform: `scale(${renderState.squashX.toFixed(3)}, ${renderState.squashY.toFixed(3)})` }}
      >
        <div className={`roaming-flip ${renderState.facingLeft ? 'is-flipped' : ''}`}>
          <NexoraMascot
            size="sm"
            mood={renderState.mood}
            style={{ width: ACTOR_WIDTH, height: ACTOR_HEIGHT }}
          />
        </div>
      </div>
    </div>
  )
}
