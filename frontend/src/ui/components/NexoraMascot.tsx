import { type CSSProperties } from 'react'

export type MascotSize = 'sm' | 'md' | 'lg' | 'xl'
export type MascotMood = 'idle' | 'happy' | 'thinking' | 'waving' | 'walking' | 'airborne'

const SIZES: Record<MascotSize, number> = { sm: 68, md: 100, lg: 150, xl: 200 }

type Props = {
  size?: MascotSize
  mood?: MascotMood
  className?: string
  style?: CSSProperties
  'aria-hidden'?: boolean
}

/**
 * NEXORA animated mascot — "Nex", a cheerful cartoon explorer character.
 *
 * Full-body cartoon character with tousled hair, expressive eyes and eyebrows,
 * a cozy indigo-violet hoodie, arms with hands, legs with cartoon sneakers,
 * and zero robotic parts. Rendered entirely with inline SVG.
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
      style={{ width: px, height: Math.round(px * 1.32), ...style }}
      aria-hidden={ariaHidden}
      role="img"
      aria-label="Nex, the NEXORA mascot"
    >
      <svg
        viewBox="0 0 240 316"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="mascot-svg"
      >
        <defs>
          {/* Skin tone */}
          <radialGradient id="c-skin" cx="48%" cy="38%" r="58%">
            <stop offset="0%" stopColor="#ffe7d1" />
            <stop offset="100%" stopColor="#f7c8a4" />
          </radialGradient>

          {/* Hair */}
          <linearGradient id="c-hair" x1="20%" y1="0%" x2="80%" y2="100%">
            <stop offset="0%" stopColor="#312e81" />
            <stop offset="100%" stopColor="#1e1b4b" />
          </linearGradient>

          {/* Hoodie */}
          <linearGradient id="c-hoodie" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#5b4ef0" />
            <stop offset="100%" stopColor="#7c3aed" />
          </linearGradient>

          {/* Hoodie shadow */}
          <linearGradient id="c-hoodie-dark" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor="#4338ca" />
            <stop offset="100%" stopColor="#3730a3" />
          </linearGradient>

          {/* Pants */}
          <linearGradient id="c-pants" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor="#27245c" />
            <stop offset="100%" stopColor="#1a1740" />
          </linearGradient>

          {/* Cheek blush */}
          <radialGradient id="c-blush" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#fb7185" stopOpacity="0.45" />
            <stop offset="100%" stopColor="#fb7185" stopOpacity="0" />
          </radialGradient>
        </defs>

        {/* ═══ LEFT LEG ═══ */}
        <g className="mascot-leg mascot-leg-l">
          <rect x="88" y="218" width="22" height="52" rx="11" fill="url(#c-pants)" />
          {/* Sneaker */}
          <path
            d="M80 264 Q80 282 92 284 L112 284 Q120 284 120 275 L118 265 Q116 258 104 258 L92 258 Q80 258 80 264Z"
            fill="#6d28d9"
          />
          <rect x="79" y="278" width="42" height="7" rx="3.5" fill="#ffffff" />
          <path d="M90 267 L106 267" stroke="#e0e7ff" strokeWidth="2.5" strokeLinecap="round" />
        </g>

        {/* ═══ RIGHT LEG ═══ */}
        <g className="mascot-leg mascot-leg-r">
          <rect x="130" y="218" width="22" height="52" rx="11" fill="url(#c-pants)" />
          <path
            d="M120 264 Q120 282 132 284 L152 284 Q160 284 160 275 L158 265 Q156 258 144 258 L132 258 Q120 258 120 264Z"
            fill="#6d28d9"
          />
          <rect x="119" y="278" width="42" height="7" rx="3.5" fill="#ffffff" />
          <path d="M130 267 L146 267" stroke="#e0e7ff" strokeWidth="2.5" strokeLinecap="round" />
        </g>

        {/* ═══ LEFT ARM & HAND ═══ */}
        <g className="mascot-arm mascot-arm-l">
          {/* Hoodie sleeve */}
          <path
            d="M78 152 Q54 166 48 198"
            stroke="url(#c-hoodie)"
            strokeWidth="22"
            strokeLinecap="round"
            fill="none"
          />
          {/* Cuff */}
          <circle cx="48" cy="200" r="11" fill="#4338ca" />
          {/* Cartoon hand */}
          <circle cx="46" cy="213" r="12" fill="url(#c-skin)" />
          <ellipse cx="56" cy="211" rx="4.5" ry="5.5" fill="url(#c-skin)" />
          <ellipse cx="40" cy="224" rx="4" ry="5" fill="#f7c8a4" />
          <ellipse cx="47" cy="226" rx="4" ry="5" fill="#f7c8a4" />
        </g>

        {/* ═══ RIGHT ARM & HAND ═══ */}
        <g className="mascot-arm mascot-arm-r">
          <path
            d="M162 152 Q186 166 192 198"
            stroke="url(#c-hoodie)"
            strokeWidth="22"
            strokeLinecap="round"
            fill="none"
          />
          <circle cx="192" cy="200" r="11" fill="#4338ca" />
          <circle cx="194" cy="213" r="12" fill="url(#c-skin)" />
          <ellipse cx="184" cy="211" rx="4.5" ry="5.5" fill="url(#c-skin)" />
          <ellipse cx="193" cy="226" rx="4" ry="5" fill="#f7c8a4" />
          <ellipse cx="200" cy="224" rx="4" ry="5" fill="#f7c8a4" />
        </g>

        {/* ═══ TORSO / HOODIE ═══ */}
        <path
          d="M72 152 Q72 136 96 136 L144 136 Q168 136 168 152 L166 216 Q166 232 146 232 L94 232 Q74 232 74 216 Z"
          fill="url(#c-hoodie)"
          className="mascot-body"
        />
        {/* Hoodie pocket */}
        <path
          d="M92 188 L148 188 L144 216 Q142 222 136 222 L104 222 Q98 222 96 216 Z"
          fill="url(#c-hoodie-dark)"
          opacity="0.45"
        />
        {/* Hoodie collar & strings */}
        <path
          d="M92 138 Q120 156 148 138"
          stroke="#3730a3"
          strokeWidth="6"
          strokeLinecap="round"
          fill="none"
        />
        <line x1="108" y1="147" x2="106" y2="174" stroke="#e0e7ff" strokeWidth="3" strokeLinecap="round" />
        <line x1="132" y1="147" x2="134" y2="174" stroke="#e0e7ff" strokeWidth="3" strokeLinecap="round" />
        <circle cx="106" cy="175" r="3" fill="#c4b5fd" />
        <circle cx="134" cy="175" r="3" fill="#c4b5fd" />

        {/* Neck */}
        <rect x="108" y="124" width="24" height="18" rx="8" fill="#f2bd94" />

        {/* ═══ HEAD & EARS ═══ */}
        <g className="mascot-head">
          {/* Ears */}
          <circle cx="67" cy="88" r="11" fill="#f7c8a4" />
          <circle cx="67" cy="88" r="5.5" fill="#e9a97c" opacity="0.6" />
          <circle cx="173" cy="88" r="11" fill="#f7c8a4" />
          <circle cx="173" cy="88" r="5.5" fill="#e9a97c" opacity="0.6" />

          {/* Back/Top Hair */}
          <path
            d="M66 84 C62 42 92 22 122 24 C154 24 178 46 174 84 C170 64 152 54 120 54 C88 54 70 64 66 84 Z"
            fill="url(#c-hair)"
          />

          {/* Face */}
          <ellipse cx="120" cy="86" rx="52" ry="48" fill="url(#c-skin)" />

          {/* Front bangs / hair tuft */}
          <path
            d="M68 78 C72 42 96 26 124 28 C150 28 170 46 172 78 C160 62 146 56 132 62 C122 50 104 52 94 64 C84 58 74 66 68 78 Z"
            fill="url(#c-hair)"
          />
          {/* Bouncy cowlick tuft */}
          <path
            d="M116 30 Q126 12 140 20 Q130 28 126 34 Z"
            fill="url(#c-hair)"
            className="mascot-tuft"
          />

          {/* Eyebrows */}
          <path
            d={mood === 'thinking' ? 'M88 66 Q98 60 108 65' : 'M88 67 Q98 62 108 66'}
            stroke="#1e1b4b"
            strokeWidth="3.2"
            strokeLinecap="round"
            fill="none"
          />
          <path
            d={mood === 'thinking' ? 'M132 68 Q142 66 152 70' : 'M132 66 Q142 62 152 67'}
            stroke="#1e1b4b"
            strokeWidth="3.2"
            strokeLinecap="round"
            fill="none"
          />

          {/* Eyes */}
          <g className="mascot-eyes">
            {/* Left eye */}
            <ellipse cx="98" cy="84" rx="10.5" ry={mood === 'happy' ? 4.5 : 12} fill="#ffffff" />
            <ellipse
              cx={mood === 'thinking' ? 96 : 100}
              cy={mood === 'thinking' ? 81 : 84}
              rx="6"
              ry={mood === 'happy' ? 3.5 : 7}
              fill="#1e1b4b"
              className="mascot-pupil"
            />
            <circle cx="102" cy="80" r="2.6" fill="#ffffff" />

            {/* Right eye */}
            <ellipse cx="142" cy="84" rx="10.5" ry={mood === 'happy' ? 4.5 : 12} fill="#ffffff" />
            <ellipse
              cx={mood === 'thinking' ? 140 : 144}
              cy={mood === 'thinking' ? 81 : 84}
              rx="6"
              ry={mood === 'happy' ? 3.5 : 7}
              fill="#1e1b4b"
              className="mascot-pupil"
            />
            <circle cx="146" cy="80" r="2.6" fill="#ffffff" />
          </g>

          {/* Blink overlay */}
          <g className="mascot-blink">
            <path d="M87 84 Q98 90 109 84" stroke="#1e1b4b" strokeWidth="3" strokeLinecap="round" fill="none" />
            <path d="M131 84 Q142 90 153 84" stroke="#1e1b4b" strokeWidth="3" strokeLinecap="round" fill="none" />
          </g>

          {/* Cute cartoon nose */}
          <path
            d="M118 93 Q122 97 118 100"
            stroke="#d98d62"
            strokeWidth="2.5"
            strokeLinecap="round"
            fill="none"
          />

          {/* Cheek blush */}
          <ellipse cx="82" cy="98" rx="10" ry="6" fill="url(#c-blush)" />
          <ellipse cx="158" cy="98" rx="10" ry="6" fill="url(#c-blush)" />

          {/* Mouth */}
          {mood === 'happy' || mood === 'airborne' ? (
            <path
              d="M105 106 Q120 122 135 106 Z"
              fill="#9f1239"
              stroke="#1e1b4b"
              strokeWidth="2.4"
              strokeLinejoin="round"
            />
          ) : mood === 'thinking' ? (
            <ellipse cx="126" cy="109" rx="5" ry="4" fill="#1e1b4b" opacity="0.7" />
          ) : (
            <path
              d="M107 107 Q120 116 133 107"
              stroke="#1e1b4b"
              strokeWidth="2.8"
              strokeLinecap="round"
              fill="none"
              className="mascot-mouth"
            />
          )}
        </g>
      </svg>
    </div>
  )
}
