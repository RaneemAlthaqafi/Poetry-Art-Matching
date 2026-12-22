import type { CSSProperties } from 'react'

export const BRAND = 'مُعلَّقة'
export const TAGLINE = 'لكلِّ قصيدةٍ لوحةٌ تُعلَّق'

/*
 * One system, one colour (currentColor): a line of one weight and round dots.
 * The word is a single connected thread that hangs from a nail by its lam, the letter in its middle.
 */
const STROKE = {
  fill: 'none',
  stroke: 'currentColor',
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
} as const

// Logotype, 150 x 77.5, drawn around the foot of the lam at (0, 0).
const WORD =
  'M58 0H-57' + // the baseline, from the mim to the ta marbuta
  'M58 0a12 12 0 1 1 0-24a12 12 0 0 1 0 24' + // mim
  'M14.84-11.33A5 5 0 0 1 19.07-19L24.93-19A5 5 0 0 1 29.16-11.33L22.85-1.34A1 1 0 0 1 21.15-1.34Z' + // ayn
  'M0 0V-62' + // lam, the thread
  'M-22 0a12 12 0 1 1 0-24a12 12 0 0 1 0 24' + // qaf
  'M-45 0V-24H-57a12 12 0 0 0 0 24' // ta marbuta: the same loop, squared where the pen enters
const WORD_DOTS = 'M-27.6-37h0M-16.4-37h0M-60.6-37h0M-49.4-37h0'
const WORD_NAIL = 'M0-65h0'

// Compact mark, 64 x 64: the heart of the word, its root (ayn, lam, qaf: "to hang"), on the same nail.
const ROOT =
  'M0 55H64M32 55V12' +
  'M44.23 45.59A4 4 0 0 1 47.64 39.5L52.36 39.5A4 4 0 0 1 55.77 45.59L50.85 53.61A1 1 0 0 1 49.15 53.61Z' +
  'M14 55a9.5 9.5 0 1 1 0-19a9.5 9.5 0 0 1 0 19'
const ROOT_DOTS = 'M8.6 25.5h0M19.4 25.5h0'
const ROOT_NAIL = 'M32 8.5h0'

type WordmarkProps = {
  /** Height of the logotype; the width follows (150 : 77.5). A number is px. Default 1em. */
  height?: number | string
  className?: string
  /** The word settles on its thread, once (skipped under prefers-reduced-motion). */
  animated?: boolean
}

/** The brand: the name drawn as one thread hanging from a nail by its lam. */
export function Wordmark({ height = '1em', className = '', animated = false }: WordmarkProps) {
  return (
    <svg
      viewBox="0 0 150 77.5"
      height={height}
      className={`inline-block w-auto overflow-visible ${className}`}
      role="img"
      aria-label={BRAND}
      {...STROKE}
    >
      <g transform="translate(74.5 72)">
        <path d={WORD_NAIL} strokeWidth="9" />
      </g>
      <g className={animated ? 'logo-hang' : undefined} style={{ transformOrigin: '74.5px 7px' } as CSSProperties}>
        <g transform="translate(74.5 72)">
          <path d={WORD} strokeWidth="5" />
          <path d={WORD_DOTS} strokeWidth="7.2" />
        </g>
      </g>
    </svg>
  )
}

type MarkProps = {
  size?: number
  className?: string
  /** The mark settles on its thread, once (skipped under prefers-reduced-motion). */
  animated?: boolean
  /** Drops the two dots of the qaf for small sizes; chosen automatically at 28px and below. */
  simple?: boolean
}

/** The compact mark for small and square places: favicon, app icon, seal. */
export function LogoMark({ size = 44, className = '', animated = false, simple }: MarkProps) {
  const small = simple ?? size <= 28
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={className} aria-hidden="true" {...STROKE}>
      <path d={ROOT_NAIL} strokeWidth="11" />
      <g className={animated ? 'logo-hang' : undefined} style={{ transformOrigin: '32px 8.5px' } as CSSProperties}>
        <path d={ROOT} strokeWidth="6.5" />
        {!small && <path d={ROOT_DOTS} strokeWidth="7.5" />}
      </g>
    </svg>
  )
}
