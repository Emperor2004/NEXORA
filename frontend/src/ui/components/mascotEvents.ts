import type { MascotMood } from './NexoraMascot'

export type MascotReaction = {
  mood: MascotMood
  quip?: string
  jump?: boolean
  durationMs?: number
}

const EVENT_NAME = 'nexora:mascot-react'

/**
 * Dispatch a global mascot reaction from any button click, decision, or async workflow outcome.
 */
export function emitMascotReaction(reaction: MascotReaction): void {
  if (typeof window === 'undefined') return
  window.dispatchEvent(new CustomEvent<MascotReaction>(EVENT_NAME, { detail: reaction }))
}

export function subscribeMascotReaction(
  handler: (reaction: MascotReaction) => void,
): () => void {
  if (typeof window === 'undefined') return () => {}
  const listener = (event: Event) => {
    const custom = event as CustomEvent<MascotReaction>
    if (custom.detail) handler(custom.detail)
  }
  window.addEventListener(EVENT_NAME, listener)
  return () => window.removeEventListener(EVENT_NAME, listener)
}

