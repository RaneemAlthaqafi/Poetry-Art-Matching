import type { ReactNode } from 'react'
import type { Painting, Verse } from '../api'
import { oldStyleDate } from '../gift/letter'
import { PARCHMENT, WaxSeal } from './LetterView'

/**
 * Desktop only: the gift as it will be opened, beside the form that writes it, changing as the
 * sender types. A small copy of the letter's parchment (or a still of the clip), so nobody has to
 * send it to find out what it looks like.
 */
export function GiftPreview({
  kind,
  pub,
  to,
  from,
  message,
  title,
  poet,
  verses,
  painting,
  seal,
}: {
  kind: 'letter' | 'video'
  pub: boolean
  to: ReactNode
  from: string
  message: string
  title: string
  poet: string
  verses: Verse[]
  painting: Painting | null
  seal: string
}) {
  const img = painting ? `/api/paintings/${encodeURIComponent(painting.id)}/w480.webp` : null
  const shown = verses.slice(0, 2)
  const caption = kind === 'video' ? 'لقطة من المقطع: اللوحة والأبيات تتوالى' : pub ? 'هكذا يظهر إهداؤك في صفحة الإهداءات' : 'هكذا تُفتح رسالتك عند من تهديه'
  return (
    <aside className="gift-preview" aria-label="معاينة الإهداء">
      <p className="mb-2.5 text-center text-xs text-paper-dim">{caption}</p>
      {kind === 'video' ? (
        <div className="relative mx-auto aspect-[4/5] w-full overflow-hidden rounded-xl bg-black shadow-[0_30px_80px_-20px_rgb(0_0_0/0.8)]">
          {img && <img src={img} alt="" className="absolute inset-0 size-full object-cover" />}
          <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/10 to-black/45" />
          {to && <p className="absolute inset-x-4 top-4 text-center font-poem text-lg text-paper drop-shadow">إلى {to}</p>}
          <div className="absolute inset-x-4 bottom-5 text-center">
            {verses[0] && (
              <p className="font-poem text-lg leading-8 text-gold drop-shadow-[0_2px_8px_rgba(0,0,0,.9)]">
                {verses[0].map((h, k) => (
                  <span key={k} className="block">
                    {h}
                  </span>
                ))}
              </p>
            )}
            {title && (
              <p className="mt-2 truncate text-[11px] text-paper-dim">
                {title}
                {poet && ` — ${poet}`}
              </p>
            )}
            {!verses[0] && message && <p className="font-poem text-base leading-7 text-paper">{message}</p>}
          </div>
        </div>
      ) : (
        <div className="relative rounded-[3px] px-6 pt-5 pb-9 shadow-[0_30px_80px_-20px_rgb(0_0_0/0.8),0_0_0_1px_rgb(120_80_30/0.25)]" style={PARCHMENT}>
          <p className="text-left font-poem text-[11px] opacity-70">{oldStyleDate(new Date().toISOString().slice(0, 10))}</p>
          <p className="mt-2 font-poem text-2xl">{to ? <>إلى {to}،</> : 'إليك،'}</p>
          {message && <p className="mt-2 line-clamp-3 font-poem text-base leading-7 whitespace-pre-line">{message}</p>}
          {img && (
            <div className="mx-auto mt-4 w-fit border-4 border-[#4a3520] bg-[#2a1d10] p-0.5 shadow-[0_10px_24px_-10px_rgb(40_20_0/0.6)]">
              <img src={img} alt="" className="max-h-40 w-auto max-w-full" />
            </div>
          )}
          {shown.length > 0 && (
            <div className="mt-4 text-center font-poem">
              {title && <p className="text-base">{title}</p>}
              {poet && <p className="text-xs opacity-70">{poet}</p>}
              <div className="mx-auto mt-1.5 mb-2 h-px w-14 bg-[rgb(90_60_20/0.4)]" />
              {shown.map((v, i) => (
                <p key={i} className="text-[15px] leading-7">
                  {v.map((h, k) => (
                    <span key={k} className="block">
                      {h}
                    </span>
                  ))}
                </p>
              ))}
              {verses.length > shown.length && <p className="leading-5 opacity-50">…</p>}
            </div>
          )}
          {!shown.length && !message && !img && <p className="mt-3 font-poem text-base leading-7 opacity-45">كلماتك تُكتب هنا…</p>}
          <p className="mt-4 text-left font-poem text-lg">{from ? `المخلص، ${from}` : 'مع خالص المودة'}</p>
          <WaxSeal letter={seal} className="absolute -bottom-5 left-1/2 size-11 -translate-x-1/2" />
        </div>
      )}
    </aside>
  )
}
