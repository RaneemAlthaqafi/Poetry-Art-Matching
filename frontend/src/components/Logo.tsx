type MarkProps = {
  size?: number
  className?: string
  /** The frame settles under its two nails, once (skipped under prefers-reduced-motion). */
  animated?: boolean
  /** Heavier drawing for small sizes; chosen automatically at 28px and below. */
  simple?: boolean
}

const GOLD = '#d6b26e'

// One flat colour on a 64 grid. The dot is a calligrapher's nuqta: a square as wide as the stroke, set on its corner.
const FRAME =
  'M51 22.25V49.25A11.5 11.5 0 0 1 39.5 60.75H24.5A11.5 11.5 0 0 1 13 49.25V33.75A11.5 11.5 0 0 1 24.5 22.25ZM43.5 29.75H20.5V53.25H43.5Z'
const NAILS = 'M25.1 3.25L30.6 8.75L25.1 14.25L19.6 8.75ZM38.9 3.25L44.4 8.75L38.9 14.25L33.4 8.75Z'
const FRAME_SMALL = 'M53 23V49A12 12 0 0 1 41 61H23A12 12 0 0 1 11 49V35A12 12 0 0 1 23 23ZM43.5 32.5H20.5V51.5H43.5Z'
const NAILS_SMALL = 'M23 3L29.5 9.5L23 16L16.5 9.5ZM41 3L47.5 9.5L41 16L34.5 9.5Z'

/**
 * The mark is the last letter of the name, the ta marbuta: its two dots are the two nails,
 * and its loop is the frame that hangs from them, with the canvas as its counter.
 */
export function LogoMark({ size = 44, className = '', animated = false, simple }: MarkProps) {
  const small = simple ?? size <= 28
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={className} fill={GOLD} aria-hidden="true">
      <path d={small ? NAILS_SMALL : NAILS} />
      <path d={small ? FRAME_SMALL : FRAME} fillRule="evenodd" className={animated ? 'logo-hang' : undefined} />
    </svg>
  )
}

/** The name in Nastaliq, the heir of Ta'liq: literally "the hanging script". */
export function Wordmark({ className = '' }: { className?: string }) {
  return <span className={`font-brand ${className}`}>مُعلَّقة</span>
}

export const BRAND = 'مُعلَّقة'
export const TAGLINE = 'لكلِّ قصيدةٍ لوحةٌ تُعلَّق'
