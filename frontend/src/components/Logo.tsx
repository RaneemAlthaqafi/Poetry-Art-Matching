import { useEffect } from 'react'
import type { CSSProperties } from 'react'
import { animate, motion, useMotionValue, useReducedMotion, useTransform } from 'motion/react'
import type { MotionValue } from 'motion/react'

export const BRAND = 'مُعلَّقة'
export const TAGLINE = 'لكلِّ قصيدةٍ لوحةٌ تُعلَّق'

/*
 * One system, one colour (currentColor): a line of one weight and round dots.
 * The word is a single connected thread that hangs from a nail by its lam, the letter in its middle.
 * Its four loops (mim, ayn, qaf, ta marbuta) share one 24 x 24 box and one gap.
 *
 * The same thread has a second state, a framed painting on the same nail. Both states are drawn with
 * the same cubic segments, so one number t (1 = the word, 0 = the frame) morphs between them:
 * the poem becomes a painting. Coordinates are around the foot of the lam, in a 150 x 77.5 box.
 */
const STROKE = {
  fill: 'none',
  stroke: 'currentColor',
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
} as const

type Shape = { base: number[]; lam: number[]; right: number[]; left: number[]; dots: number[] }

// right: mim, then ayn, to the foot of the lam. left: ta marbuta, then qaf, to the foot of the lam.
const WORD: Shape = {
  base: [59, 0, -59, 0],
  lam: [0, 0, 0, -62],
  right: [
    59, 0, 65.63, 0, 71, -5.37, 71, -12, 71, -18.63, 65.63, -24, 59, -24, 52.37, -24, 47, -18.63, 47, -12, 47,
    -5.37, 52.37, 0, 59, 0, 47, 0, 35, 0, 23, 0, 23.48, 0, 23.96, 0, 24.45, 0, 25.62, 0, 26.67, -0.73, 27.07,
    -1.83, 28.73, -6.33, 30.38, -10.83, 32.03, -15.33, 33.47, -19.25, 30.57, -23.4, 26.4, -23.4, 24.13, -23.4,
    21.87, -23.4, 19.6, -23.4, 15.43, -23.4, 12.53, -19.25, 13.97, -15.33, 15.62, -10.83, 17.27, -6.33, 18.93,
    -1.83, 19.33, -0.73, 20.38, 0, 21.55, 0, 22.04, 0, 22.52, 0, 23, 0, 15.33, 0, 7.67, 0, 0, 0,
  ],
  left: [
    -59, 0, -65.63, 0, -71, -5.37, -71, -12, -71, -18.63, -65.63, -24, -59, -24, -56.67, -24, -54.33, -24, -52,
    -24, -49.24, -24, -47, -21.76, -47, -19, -47, -12.67, -47, -6.33, -47, 0, -39, 0, -31, 0, -23, 0, -29.63, 0,
    -35, -5.37, -35, -12, -35, -18.63, -29.63, -24, -23, -24, -16.37, -24, -11, -18.63, -11, -12, -11, -5.37,
    -16.37, 0, -23, 0, -15.33, 0, -7.67, 0, 0, 0,
  ],
  dots: [-28.6, -37, -17.4, -37, -64.6, -37, -53.4, -37],
}
// The frame: the baseline is its bottom edge, each side chain a half of its outline, the dots gather in the nail.
const FRAME: Shape = {
  base: [31, 0, -31, 0],
  lam: [0, -46, 0, -62],
  right: [
    31, 0, 33.39, 0, 35.68, -0.95, 37.36, -2.64, 39.05, -4.32, 40, -6.61, 40, -9, 40, -12.17, 40, -15.33, 40,
    -18.5, 40, -21.67, 40, -24.83, 40, -28, 40, -31, 40, -34, 40, -37, 40, -38.58, 39.58, -40.13, 38.79, -41.5, 38,
    -42.87, 36.87, -44, 35.5, -44.79, 34.13, -45.58, 32.58, -46, 31, -46, 29.83, -46, 28.67, -46, 27.5, -46, 26.33,
    -46, 25.17, -46, 24, -46, 22.83, -46, 21.67, -46, 20.5, -46, 19.33, -46, 18.17, -46, 17, -46, 15.83, -46,
    14.67, -46, 13.5, -46, 12.33, -46, 11.17, -46, 10, -46, 6.67, -46, 3.33, -46, 0, -46,
  ],
  left: [
    -31, 0, -33.39, 0, -35.68, -0.95, -37.36, -2.64, -39.05, -4.32, -40, -6.61, -40, -9, -40, -11.11, -40, -13.22,
    -40, -15.33, -40, -17.44, -40, -19.56, -40, -21.67, -40, -23.78, -40, -25.89, -40, -28, -40, -31, -40, -34,
    -40, -37, -40, -39.39, -39.05, -41.68, -37.36, -43.36, -35.68, -45.05, -33.39, -46, -31, -46, -27.5, -46, -24,
    -46, -20.5, -46, -17, -46, -13.5, -46, -10, -46, -6.67, -46, -3.33, -46, 0, -46,
  ],
  dots: [0, -65, 0, -65, 0, -65, 0, -65],
}
const NAIL = 'M0-65h0'

const r2 = (n: number) => Math.round(n * 100) / 100
const mix = (a: number[], b: number[], t: number) => a.map((v, i) => r2(v + (b[i] - v) * t))
const line = (p: number[]) => `M${p[0]} ${p[1]}L${p[2]} ${p[3]}`
const curve = (p: number[]) => {
  let d = `M${p[0]} ${p[1]}`
  for (let i = 2; i < p.length; i += 6) d += `C${p.slice(i, i + 6).join(' ')}`
  return d
}
const threadAt = (t: number) =>
  line(mix(FRAME.base, WORD.base, t)) +
  line(mix(FRAME.lam, WORD.lam, t)) +
  curve(mix(FRAME.right, WORD.right, t)) +
  curve(mix(FRAME.left, WORD.left, t))
const dotsAt = (t: number) => {
  const p = mix(FRAME.dots, WORD.dots, t)
  return `M${p[0]} ${p[1]}h0M${p[2]} ${p[3]}h0M${p[4]} ${p[5]}h0M${p[6]} ${p[7]}h0`
}

// ?logoT=0..1 freezes every logotype at that point of the morph, to inspect it.
const FROZEN: number | null = (() => {
  if (typeof window === 'undefined') return null
  const v = new URLSearchParams(window.location.search).get('logoT')
  const n = v === null || v === '' ? NaN : Number(v)
  return Number.isFinite(n) ? Math.min(1, Math.max(0, n)) : null
})()

function Thread({ t }: { t: MotionValue<number> }) {
  const thread = useTransform(t, threadAt)
  const dots = useTransform(t, dotsAt)
  return (
    <g transform="translate(75 72)">
      <motion.path d={thread} strokeWidth="5" />
      <motion.path d={dots} strokeWidth="7.2" />
      <path d={NAIL} strokeWidth="9" />
    </g>
  )
}

type WordmarkProps = {
  /** Height of the logotype; the width follows (150 : 77.5). A number is px. Default 1em. */
  height?: number | string
  className?: string
  /** On the first page load it appears as the frame and turns into the word (skipped under prefers-reduced-motion). */
  animated?: boolean
}

let introPlayed = false

/** The brand: the name drawn as one thread hanging from a nail by its lam. */
export function Wordmark({ height = '1em', className = '', animated = false }: WordmarkProps) {
  const reduced = useReducedMotion()
  const play = animated && !reduced && !introPlayed && FROZEN === null
  const t = useMotionValue(FROZEN ?? (play ? 0 : 1))
  useEffect(() => {
    if (!play) return
    introPlayed = true
    const run = animate(t, 1, { delay: 0.35, duration: 0.9, ease: 'easeInOut' })
    return () => run.stop()
    // once per page load
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  return (
    <svg
      viewBox="0 0 150 77.5"
      height={height}
      className={`inline-block w-auto ${className}`}
      role="img"
      aria-label={BRAND}
      {...STROKE}
    >
      <Thread t={t} />
    </svg>
  )
}

/** A waiting sign: the word turns into a frame and back, gently, for as long as it is shown. */
export function LogoLoader({ height = 56, className = '' }: { height?: number | string; className?: string }) {
  const reduced = useReducedMotion()
  const t = useMotionValue(FROZEN ?? 1)
  useEffect(() => {
    if (reduced || FROZEN !== null) return
    const run = animate(t, [1, 0, 0, 1, 1], {
      duration: 2.4,
      times: [0, 0.4, 0.52, 0.92, 1],
      ease: 'easeInOut',
      repeat: Infinity,
    })
    return () => run.stop()
  }, [reduced, t])
  return (
    <svg viewBox="0 0 150 77.5" height={height} className={`block w-auto ${className}`} aria-hidden="true" {...STROKE}>
      <Thread t={t} />
    </svg>
  )
}

// Compact mark, 64 x 64: the heart of the word, its root (ayn, lam, qaf: "to hang"), on the same nail.
const ROOT =
  'M0 55H64M32 55V12M50 55C50.38 55 50.76 55 51.15 55C52.07 55 52.91 54.42 53.22 53.55C54.54 49.99 55.84 46.43 57.15 42.86C58.29 39.76 55.99 36.48 52.69 36.48C50.89 36.48 49.11 36.48 47.31 36.48C44.01 36.48 41.71 39.76 42.85 42.86C44.16 46.43 45.46 49.99 46.78 53.55C47.09 54.42 47.93 55 48.85 55C49.24 55 49.62 55 50 55ZM14 55a9.5 9.5 0 1 1 0-19a9.5 9.5 0 0 1 0 19'
const ROOT_DOTS = 'M8.6 25.5h0M19.4 25.5h0'
const ROOT_NAIL = 'M32 8.5h0'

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
