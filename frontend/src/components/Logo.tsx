import { useId } from 'react'

type MarkProps = {
  size?: number
  className?: string
  /** Swing gently into rest on the nail, once (skipped under prefers-reduced-motion). */
  animated?: boolean
  /** Bolder, simplified drawing for small sizes; chosen automatically at 28px and below. */
  simple?: boolean
}

/**
 * The mark: an arched frame hung by one thread from a gilded nail. Inside it a painting
 * and a poem at once: a wax-red sun (the seal of a gift) setting over two dunes, which are
 * the two hemistichs of a single bayt, drawn as tapering calligraphic strokes.
 */
export function LogoMark({ size = 44, className = '', animated = false, simple }: MarkProps) {
  const id = useId().replace(/:/g, '')
  const gold = `${id}g`
  const small = simple ?? size <= 28

  if (small) {
    return (
      <svg viewBox="0 0 64 64" width={size} height={size} className={className} aria-hidden="true">
        <defs>
          <linearGradient id={gold} x1="12" y1="10" x2="52" y2="60" gradientUnits="userSpaceOnUse">
            <stop offset="0" stopColor="#f1d89d" />
            <stop offset=".5" stopColor="#d6b26e" />
            <stop offset="1" stopColor="#9c7637" />
          </linearGradient>
        </defs>
        <circle cx="32" cy="7" r="3.4" fill={`url(#${gold})`} />
        <path
          d="M14 58V36A23 23 0 0 1 32 13.55 23 23 0 0 1 50 36v22Z"
          fill="#1d1914"
          stroke={`url(#${gold})`}
          strokeWidth="5.2"
          strokeLinejoin="round"
        />
        <circle cx="38" cy="34" r="6" fill="#a83a31" />
        <path
          d="M47 42.5c-6-1.2-11 1.6-16 2.7-4.6 1-9.2.3-12.6-2.4 2.8 5 7.8 7.3 13 6.6 5.6-.7 9.8-3.6 15.4-2.6Z"
          fill={`url(#${gold})`}
        />
      </svg>
    )
  }

  const field = `${id}f`
  const sun = `${id}s`
  const halo = `${id}h`
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={className} aria-hidden="true">
      <defs>
        <linearGradient id={gold} x1="14" y1="12" x2="50" y2="60" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#f4dea6" />
          <stop offset=".38" stopColor="#d6b26e" />
          <stop offset=".72" stopColor="#b48c48" />
          <stop offset="1" stopColor="#7d5c27" />
        </linearGradient>
        <linearGradient id={field} x1="0" y1="14" x2="0" y2="58" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#2b231b" />
          <stop offset="1" stopColor="#14110e" />
        </linearGradient>
        <radialGradient id={sun} cx="36.2" cy="33.4" r="5.4" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#c4544a" />
          <stop offset=".65" stopColor="#8f2f28" />
          <stop offset="1" stopColor="#6c211c" />
        </radialGradient>
        <radialGradient id={halo} cx="37.5" cy="35" r="11" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#c9563f" stopOpacity=".32" />
          <stop offset="1" stopColor="#c9563f" stopOpacity="0" />
        </radialGradient>
      </defs>

      {/* the nail stays put; everything else hangs from it */}
      <circle cx="32" cy="4.6" r="2.5" fill={`url(#${gold})`} />
      <circle cx="31.3" cy="3.9" r=".8" fill="#fff3d2" opacity=".8" />

      <g className={animated ? 'logo-swing' : undefined}>
        <path d="M32 7.1v4" stroke="#c9a45c" strokeWidth="1.1" strokeLinecap="round" />
        <path d="M16.8 57.2V34.5A20.2 20.2 0 0 1 32 14.93 20.2 20.2 0 0 1 47.2 34.5v22.7Z" fill={`url(#${field})`} />
        <circle cx="37.5" cy="35" r="11" fill={`url(#${halo})`} />
        <circle cx="37.5" cy="35" r="4.6" fill={`url(#${sun})`} />
        {/* the bayt: sadr above, ajuz below */}
        <path
          d="M46.6 40C41 39.2 36 41.7 31 42.8 26 43.8 21.5 43 18.1 40.6 21.3 44.7 26 46.6 31 46 36.4 45.4 40.6 42.8 46.3 43.5Z"
          fill={`url(#${gold})`}
        />
        <path
          d="M44.8 48.3C40.2 47.8 35.6 49.7 31 50.5 27 51.2 23 50.8 19.9 48.9 22.9 52.5 27 53.7 31 53.3 35.6 52.8 39.6 50.7 44.6 51.3Z"
          fill="#a8833f"
        />
        {/* gilded frame, with a fine bevel ridge catching the light */}
        <path
          d="M15 59V34.5A22 22 0 0 1 32 13.08 22 22 0 0 1 49 34.5V59Z"
          fill="none"
          stroke={`url(#${gold})`}
          strokeWidth="3.6"
          strokeLinejoin="round"
        />
        <path d="M16.4 57.6V34.5A20.6 20.6 0 0 1 32 14.52" fill="none" stroke="#fff0c8" strokeWidth=".55" opacity=".55" />
        <circle cx="32" cy="11.9" r="1.15" fill="none" stroke="#e7c98a" strokeWidth=".9" />
      </g>
    </svg>
  )
}

/** The name in Nastaliq, the heir of Ta'liq: literally "the hanging script". */
export function Wordmark({ className = '' }: { className?: string }) {
  return <span className={`font-brand ${className}`}>مُعلَّقة</span>
}

export const BRAND = 'مُعلَّقة'
export const TAGLINE = 'لكلِّ قصيدةٍ لوحةٌ تُعلَّق'
