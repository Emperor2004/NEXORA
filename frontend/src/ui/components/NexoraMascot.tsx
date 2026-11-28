import { type CSSProperties } from 'react'

type MascotSize = 'sm' | 'md' | 'lg'
type MascotMood = 'idle' | 'happy' | 'thinking' | 'waving'

const SIZES: Record<MascotSize, number> = { sm: 48, md: 80, lg: 140 }

type Props = {
  size?: MascotSize
  mood?: MascotMood
  className?: string
  style?: CSSProperties
  'aria-hidden'?: boolean
}

/**
 * NEXORA animated mascot — "Nex", a friendly orbit-bot guide.
 *
 * A round bot head with animated eyes and an orbiting ring, rendered
 * entirely with inline SVG so there are no external asset dependencies.
 * Mood controls the eye expression and body animation variant.
 */
export function NexoraMascot({
  size = 'md',
  mood = 'idle',
  className = '',
  style,
  'aria-hidden': ariaHidden = true,
}: Props) {
  const px = SIZES[size]
  const moodClass = `mascot-${mood}`

  return (
    <div
      className={`mascot ${moodClass} ${className}`.trim()}
      style={{ width: px, height: px, ...style }}
      aria-hidden={ariaHidden}
      role="img"
      aria-label="Nex, the NEXORA mascot"
    >
      <svg
        viewBox="0 0 200 200"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="mascot-svg"
      >
        <defs>
          {/* Head gradient */}
          <radialGradient id="headGrad" cx="50%" cy="40%" r="50%">
            <stop offset="0%" stopColor="#7c6bf5" />
            <stop offset="100%" stopColor="#4338ca" />
          </radialGradient>

          {/* Glow */}
          <radialGradient id="glowGrad" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#a78bfa" stopOpacity="0.5" />
            <stop offset="100%" stopColor="#a78bfa" stopOpacity="0" />
          </radialGradient>

          {/* Orbit ring gradient */}
          <linearGradient id="ringGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#c4b5fd" />
            <stop offset="50%" stopColor="#818cf8" />
            <stop offset="100%" stopColor="#6d28d9" />
          </linearGradient>

          {/* Antenna glow */}
          <radialGradient id="antennaGlow" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#e0e7ff" />
            <stop offset="100%" stopColor="#a78bfa" />
          </radialGradient>

          {/* Cheek blush */}
          <radialGradient id="blushGrad" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#c084fc" stopOpacity="0.45" />
            <stop offset="100%" stopColor="#c084fc" stopOpacity="0" />
          </radialGradient>
        </defs>

        {/* Background glow pulse */}
        <circle cx="100" cy="108" r="88" fill="url(#glowGrad)" className="mascot-glow" />

        {/* Orbit ring */}
        <g className="mascot-orbit">
          <ellipse
            cx="100"
            cy="108"
            rx="82"
            ry="28"
            stroke="url(#ringGrad)"
            strokeWidth="3"
            strokeLinecap="round"
            strokeDasharray="8 12"
            fill="none"
            opacity="0.7"
          />
          {/* Orbiting dot */}
          <circle cx="182" cy="108" r="5" fill="#c4b5fd" className="mascot-orb-dot">
            <animateMotion
              dur="4s"
              repeatCount="indefinite"
              path="M82,0 A82,28 0 1 1 -82,0 A82,28 0 1 1 82,0"
            />
          </circle>
        </g>

        {/* Body / Head — the main circle */}
        <circle cx="100" cy="100" r="52" fill="url(#headGrad)" className="mascot-head" />

        {/* Face shine highlight */}
        <ellipse cx="86" cy="82" rx="22" ry="14" fill="white" opacity="0.12" />

        {/* Antenna */}
        <g className="mascot-antenna">
          <line x1="100" y1="48" x2="100" y2="30" stroke="#a78bfa" strokeWidth="3" strokeLinecap="round" />
          <circle cx="100" cy="26" r="6" fill="url(#antennaGlow)" className="mascot-antenna-tip" />
        </g>

        {/* Eyes */}
        <g className="mascot-eyes">
          {/* Left eye */}
          <ellipse cx="82" cy="96" rx="8" ry={mood === 'happy' ? 4 : 9} fill="white" />
          <ellipse
            cx={mood === 'thinking' ? 80 : 83}
            cy={mood === 'thinking' ? 94 : 96}
            rx="4.5"
            ry={mood === 'happy' ? 3 : 5}
            fill="#1e1b4b"
            className="mascot-pupil mascot-pupil-l"
          />
          {/* Eye sparkle */}
          <circle cx="85" cy="93" r="2" fill="white" opacity="0.9" />

          {/* Right eye */}
          <ellipse cx="118" cy="96" rx="8" ry={mood === 'happy' ? 4 : 9} fill="white" />
          <ellipse
            cx={mood === 'thinking' ? 116 : 119}
            cy={mood === 'thinking' ? 94 : 96}
            rx="4.5"
            ry={mood === 'happy' ? 3 : 5}
            fill="#1e1b4b"
            className="mascot-pupil mascot-pupil-r"
          />
          {/* Eye sparkle */}
          <circle cx="121" cy="93" r="2" fill="white" opacity="0.9" />
        </g>

        {/* Blink overlay — hidden by default, shown by animation */}
        <g className="mascot-blink">
          <ellipse cx="82" cy="96" rx="9" ry="1.5" fill="#4338ca" />
          <ellipse cx="118" cy="96" rx="9" ry="1.5" fill="#4338ca" />
        </g>

        {/* Mouth */}
        {mood === 'happy' ? (
          <path
            d="M90 112 Q100 122 110 112"
            stroke="#1e1b4b"
            strokeWidth="2.5"
            strokeLinecap="round"
            fill="none"
          />
        ) : mood === 'thinking' ? (
          <ellipse cx="104" cy="114" rx="5" ry="4" fill="#1e1b4b" opacity="0.6" />
        ) : (
          <path
            d="M90 113 Q100 119 110 113"
            stroke="#1e1b4b"
            strokeWidth="2.5"
            strokeLinecap="round"
            fill="none"
            className="mascot-mouth"
          />
        )}

        {/* Cheek blush */}
        <circle cx="68" cy="106" r="10" fill="url(#blushGrad)" />
        <circle cx="132" cy="106" r="10" fill="url(#blushGrad)" />

        {/* Waving arm — only for 'waving' mood */}
        {mood === 'waving' && (
          <g className="mascot-wave-arm">
            <path
              d="M148 108 Q160 90 168 78"
              stroke="#6d28d9"
              strokeWidth="6"
              strokeLinecap="round"
              fill="none"
            />
            {/* Hand */}
            <circle cx="168" cy="74" r="8" fill="#7c6bf5" />
            {/* Fingers */}
            <path
              d="M164 68 Q162 60 166 58 M168 66 Q168 58 172 56 M172 68 Q174 60 178 60"
              stroke="#a78bfa"
              strokeWidth="2"
              strokeLinecap="round"
              fill="none"
            />
          </g>
        )}
      </svg>
    </div>
  )
}
