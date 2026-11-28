import { type CSSProperties } from 'react'

export type MascotSize = 'sm' | 'md' | 'lg' | 'xl'
export type MascotMood = 'idle' | 'happy' | 'thinking' | 'waving' | 'walking'

const SIZES: Record<MascotSize, number> = { sm: 64, md: 110, lg: 180, xl: 240 }

type Props = {
  size?: MascotSize
  mood?: MascotMood
  className?: string
  style?: CSSProperties
  'aria-hidden'?: boolean
}

/**
 * NEXORA animated mascot — "Nex", a friendly full-body orbit-bot guide.
 *
 * A round bot head on a capsule torso with jointed arms (hands with fingers),
 * legs (with sneaker-style feet), an orbiting ring, and an antenna.
 * Rendered entirely with inline SVG — zero external assets.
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
      style={{ width: px, height: px * 1.35, ...style }}
      aria-hidden={ariaHidden}
      role="img"
      aria-label="Nex, the NEXORA mascot"
    >
      <svg
        viewBox="0 0 240 320"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="mascot-svg"
      >
        <defs>
          {/* Head gradient */}
          <radialGradient id="nex-head" cx="50%" cy="38%" r="55%">
            <stop offset="0%" stopColor="#8b7cf6" />
            <stop offset="100%" stopColor="#4338ca" />
          </radialGradient>

          {/* Body gradient */}
          <linearGradient id="nex-body" x1="50%" y1="0%" x2="50%" y2="100%">
            <stop offset="0%" stopColor="#5b4ee8" />
            <stop offset="100%" stopColor="#3730a3" />
          </linearGradient>

          {/* Limb gradient */}
          <linearGradient id="nex-limb" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor="#6d5fec" />
            <stop offset="100%" stopColor="#4338ca" />
          </linearGradient>

          {/* Shoe gradient */}
          <linearGradient id="nex-shoe" x1="50%" y1="0%" x2="50%" y2="100%">
            <stop offset="0%" stopColor="#312e81" />
            <stop offset="100%" stopColor="#1e1b4b" />
          </linearGradient>

          {/* Glow */}
          <radialGradient id="nex-glow" cx="50%" cy="45%" r="50%">
            <stop offset="0%" stopColor="#a78bfa" stopOpacity="0.4" />
            <stop offset="100%" stopColor="#a78bfa" stopOpacity="0" />
          </radialGradient>

          {/* Orbit ring */}
          <linearGradient id="nex-ring" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#c4b5fd" />
            <stop offset="50%" stopColor="#818cf8" />
            <stop offset="100%" stopColor="#6d28d9" />
          </linearGradient>

          {/* Antenna tip */}
          <radialGradient id="nex-tip" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#e0e7ff" />
            <stop offset="100%" stopColor="#a78bfa" />
          </radialGradient>

          {/* Cheek blush */}
          <radialGradient id="nex-blush" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#c084fc" stopOpacity="0.5" />
            <stop offset="100%" stopColor="#c084fc" stopOpacity="0" />
          </radialGradient>

          {/* Hand gradient */}
          <radialGradient id="nex-hand" cx="45%" cy="40%" r="55%">
            <stop offset="0%" stopColor="#8b7cf6" />
            <stop offset="100%" stopColor="#6d5fec" />
          </radialGradient>

          {/* Belly badge */}
          <linearGradient id="nex-badge" x1="50%" y1="0%" x2="50%" y2="100%">
            <stop offset="0%" stopColor="#818cf8" stopOpacity="0.5" />
            <stop offset="100%" stopColor="#6366f1" stopOpacity="0.2" />
          </linearGradient>
        </defs>

        {/* ═══ BACKGROUND GLOW ═══ */}
        <ellipse cx="120" cy="160" rx="110" ry="145" fill="url(#nex-glow)" className="mascot-glow" />

        {/* ═══ ORBIT RING (around whole body) ═══ */}
        <g className="mascot-orbit">
          <ellipse
            cx="120" cy="150"
            rx="108" ry="36"
            stroke="url(#nex-ring)"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeDasharray="8 14"
            fill="none"
            opacity="0.6"
          />
          <circle r="4.5" fill="#c4b5fd" className="mascot-orb-dot">
            <animateMotion
              dur="5s"
              repeatCount="indefinite"
              path="M108,0 A108,36 0 1 1 -108,0 A108,36 0 1 1 108,0"
            />
          </circle>
        </g>

        {/* ═══ LEFT LEG ═══ */}
        <g className="mascot-leg mascot-leg-l">
          {/* Upper leg */}
          <rect x="88" y="222" width="18" height="38" rx="9" fill="url(#nex-limb)" />
          {/* Lower leg */}
          <rect x="86" y="252" width="20" height="30" rx="9" fill="url(#nex-limb)" />
          {/* Shoe */}
          <path
            d="M82 274 Q82 288 92 290 L108 290 Q116 290 116 282 L116 274 Q116 268 104 268 L92 268 Q82 268 82 274Z"
            fill="url(#nex-shoe)"
          />
          {/* Shoe sole */}
          <rect x="82" y="287" width="34" height="5" rx="2.5" fill="#0f0e26" opacity="0.6" />
          {/* Shoe stripe */}
          <path d="M88 280 L110 280" stroke="#818cf8" strokeWidth="2" strokeLinecap="round" opacity="0.7" />
        </g>

        {/* ═══ RIGHT LEG ═══ */}
        <g className="mascot-leg mascot-leg-r">
          <rect x="134" y="222" width="18" height="38" rx="9" fill="url(#nex-limb)" />
          <rect x="134" y="252" width="20" height="30" rx="9" fill="url(#nex-limb)" />
          <path
            d="M124 274 Q124 288 134 290 L150 290 Q158 290 158 282 L158 274 Q158 268 146 268 L134 268 Q124 268 124 274Z"
            fill="url(#nex-shoe)"
          />
          <rect x="124" y="287" width="34" height="5" rx="2.5" fill="#0f0e26" opacity="0.6" />
          <path d="M130 280 L152 280" stroke="#818cf8" strokeWidth="2" strokeLinecap="round" opacity="0.7" />
        </g>

        {/* ═══ LEFT ARM ═══ */}
        <g className="mascot-arm mascot-arm-l">
          {/* Upper arm */}
          <rect x="46" y="150" width="16" height="40" rx="8" fill="url(#nex-limb)" />
          {/* Forearm */}
          <rect x="44" y="182" width="18" height="34" rx="9" fill="url(#nex-limb)" />
          {/* Hand */}
          <circle cx="53" cy="222" r="13" fill="url(#nex-hand)" />
          {/* Thumb */}
          <ellipse cx="41" cy="218" rx="5" ry="6" fill="url(#nex-hand)" />
          {/* Fingers */}
          <ellipse cx="47" cy="234" rx="4" ry="5.5" fill="#7c6bf5" />
          <ellipse cx="55" cy="236" rx="4" ry="5.5" fill="#7c6bf5" />
          <ellipse cx="62" cy="233" rx="3.5" ry="5" fill="#7c6bf5" />
        </g>

        {/* ═══ RIGHT ARM ═══ */}
        <g className="mascot-arm mascot-arm-r">
          <rect x="178" y="150" width="16" height="40" rx="8" fill="url(#nex-limb)" />
          <rect x="178" y="182" width="18" height="34" rx="9" fill="url(#nex-limb)" />
          <circle cx="187" cy="222" r="13" fill="url(#nex-hand)" />
          <ellipse cx="199" cy="218" rx="5" ry="6" fill="url(#nex-hand)" />
          <ellipse cx="181" cy="234" rx="4" ry="5.5" fill="#7c6bf5" />
          <ellipse cx="189" cy="236" rx="4" ry="5.5" fill="#7c6bf5" />
          <ellipse cx="196" cy="233" rx="3.5" ry="5" fill="#7c6bf5" />
        </g>

        {/* ═══ BODY / TORSO ═══ */}
        <rect x="72" y="140" width="96" height="90" rx="32" fill="url(#nex-body)" className="mascot-body" />

        {/* Belly badge / screen */}
        <rect x="96" y="165" width="48" height="36" rx="10" fill="url(#nex-badge)" stroke="#818cf8" strokeWidth="1.5" strokeOpacity="0.4" />
        {/* Badge "N" letter */}
        <text x="120" y="190" textAnchor="middle" fontFamily="Manrope, system-ui, sans-serif" fontWeight="800" fontSize="22" fill="#c4b5fd" opacity="0.8">N</text>

        {/* Neck connector */}
        <rect x="102" y="126" width="36" height="20" rx="10" fill="#4c3fc4" />

        {/* ═══ HEAD ═══ */}
        <circle cx="120" cy="86" r="52" fill="url(#nex-head)" className="mascot-head" />

        {/* Face shine */}
        <ellipse cx="104" cy="68" rx="24" ry="14" fill="white" opacity="0.1" />

        {/* ═══ ANTENNA ═══ */}
        <g className="mascot-antenna">
          <line x1="120" y1="34" x2="120" y2="12" stroke="#a78bfa" strokeWidth="3" strokeLinecap="round" />
          <circle cx="120" cy="8" r="6.5" fill="url(#nex-tip)" className="mascot-antenna-tip" />
        </g>

        {/* ═══ EYES ═══ */}
        <g className="mascot-eyes">
          {/* Left eye white */}
          <ellipse cx="100" cy="84" rx="10" ry={mood === 'happy' ? 5 : 11} fill="white" />
          {/* Left pupil */}
          <ellipse
            cx={mood === 'thinking' ? 98 : 101}
            cy={mood === 'thinking' ? 82 : 84}
            rx="5"
            ry={mood === 'happy' ? 3.5 : 6}
            fill="#1e1b4b"
            className="mascot-pupil mascot-pupil-l"
          />
          <circle cx="103" cy="80" r="2.5" fill="white" opacity="0.9" />

          {/* Right eye white */}
          <ellipse cx="140" cy="84" rx="10" ry={mood === 'happy' ? 5 : 11} fill="white" />
          {/* Right pupil */}
          <ellipse
            cx={mood === 'thinking' ? 138 : 141}
            cy={mood === 'thinking' ? 82 : 84}
            rx="5"
            ry={mood === 'happy' ? 3.5 : 6}
            fill="#1e1b4b"
            className="mascot-pupil mascot-pupil-r"
          />
          <circle cx="143" cy="80" r="2.5" fill="white" opacity="0.9" />
        </g>

        {/* Blink overlay */}
        <g className="mascot-blink">
          <ellipse cx="100" cy="84" rx="11" ry="2" fill="#4338ca" />
          <ellipse cx="140" cy="84" rx="11" ry="2" fill="#4338ca" />
        </g>

        {/* ═══ MOUTH ═══ */}
        {mood === 'happy' ? (
          <path
            d="M108 102 Q120 115 132 102"
            stroke="#1e1b4b"
            strokeWidth="2.5"
            strokeLinecap="round"
            fill="none"
          />
        ) : mood === 'thinking' ? (
          <ellipse cx="124" cy="104" rx="5.5" ry="4.5" fill="#1e1b4b" opacity="0.55" />
        ) : (
          <path
            d="M108 103 Q120 110 132 103"
            stroke="#1e1b4b"
            strokeWidth="2.5"
            strokeLinecap="round"
            fill="none"
            className="mascot-mouth"
          />
        )}

        {/* Cheek blush */}
        <circle cx="82" cy="96" r="11" fill="url(#nex-blush)" />
        <circle cx="158" cy="96" r="11" fill="url(#nex-blush)" />

        {/* ═══ EAR PANELS ═══ */}
        <rect x="64" y="76" width="8" height="18" rx="4" fill="#3730a3" opacity="0.7" />
        <rect x="168" y="76" width="8" height="18" rx="4" fill="#3730a3" opacity="0.7" />

        {/* ═══ SHADOW under feet ═══ */}
        <ellipse cx="120" cy="296" rx="52" ry="6" fill="#1e1b4b" opacity="0.12" className="mascot-shadow" />
      </svg>
    </div>
  )
}
