/** The mark: a gilded frame hung from a nail, and inside it a verse (two hemistichs per line). */
export function LogoMark({ size = 44, className = '' }: { size?: number; className?: string }) {
  return (
    <svg viewBox="0 0 48 48" width={size} height={size} className={className} aria-hidden="true">
      <circle cx="24" cy="5" r="2.2" fill="#d6b26e" />
      <path d="M24 5 L9 17 M24 5 L39 17" stroke="#d6b26e" strokeWidth="1.3" strokeLinecap="round" opacity=".75" />
      <rect x="7" y="17" width="34" height="26" rx="2.5" fill="#1b1814" stroke="#d6b26e" strokeWidth="2.6" />
      <rect x="11.5" y="21.5" width="25" height="17" rx="1" fill="none" stroke="#a8833f" strokeWidth=".8" opacity=".7" />
      <g stroke="#f3ead8" strokeWidth="2" strokeLinecap="round">
        <path d="M15 27h7 M26 27h7" />
        <path d="M15 33h7 M26 33h7" opacity=".55" />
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
