import { Check, CloudRain, Copy, Download, Film, Flame, Mail, MessageCircle, Mic, Share2, Volume2, X } from 'lucide-react'
import { motion } from 'motion/react'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { Ambience } from '../ambience'
import { api, type Painting, type Poem } from '../api'
import { letterLink } from '../gift/letter'
import { canMakeVideo, formats, renderGift, type Format, type GiftVideo, type Timed } from '../gift/video'
import type { useVoiceRecorder } from '../useVoiceRecorder'

type Take = ReturnType<typeof useVoiceRecorder>['take']

/** Gift the poem: as a letter (a link that carries itself) or as a clip sized for where it will be shared. */
export function GiftDialog({
  poem,
  painting,
  verseIds,
  take,
  speed,
  onClose,
}: {
  poem: Poem
  painting: Painting
  verseIds: number[]
  take: Take
  speed: number
  onClose: () => void
}) {
  const [to, setTo] = useState('')
  const [from, setFrom] = useState('')
  const [message, setMessage] = useState('')
  const [fx, setFx] = useState<Set<Ambience>>(new Set(['rain']))
  const [useVoice, setUseVoice] = useState(!!take)
  const [kind, setKind] = useState<'letter' | 'video'>('letter')

  // the verses the gift carries: those the reader recorded, or those selected on the page
  const ids = useVoice && take ? take.verses : verseIds.length ? verseIds : poem.verses.map((_, i) => i)
  const verses = ids.map((i) => poem.verses[i]).filter(Boolean)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const toggleFx = (k: Ambience) => {
    const next = new Set(fx)
    if (next.has(k)) next.delete(k)
    else next.add(k)
    setFx(next)
  }

  const input = 'w-full rounded-xl border border-line bg-ink/60 px-3 py-2 text-sm text-paper outline-none placeholder:text-muted focus:border-gold/60'

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      className="fixed inset-0 z-50 grid place-items-center overflow-y-auto bg-black/75 p-4 backdrop-blur-sm"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="أهدِ القصيدة"
    >
      <motion.div
        initial={{ y: 16, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        className="panel my-6 w-full max-w-xl !bg-ink-2 p-6"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="font-poem text-3xl text-paper">أهدِ القصيدة</h2>
            <p className="mt-1 text-sm text-muted">
              «{poem.title}» مع لوحة {painting.title_ar || painting.title}
            </p>
          </div>
          <button onClick={onClose} className="grid size-9 place-items-center rounded-full text-muted hover:bg-ink-3 hover:text-paper" aria-label="إغلاق">
            <X size={18} />
          </button>
        </div>

        <div className="mt-5 grid grid-cols-2 gap-3">
          <label className="text-xs text-paper-dim">
            إلى
            <input value={to} onChange={(e) => setTo(e.target.value.slice(0, 60))} placeholder="اسم من تهديه" className={`${input} mt-1`} />
          </label>
          <label className="text-xs text-paper-dim">
            من
            <input value={from} onChange={(e) => setFrom(e.target.value.slice(0, 60))} placeholder="اسمك" className={`${input} mt-1`} />
          </label>
          <label className="col-span-2 text-xs text-paper-dim">
            كلمة الإهداء <span className="text-muted">(اختيارية)</span>
            <textarea
              value={message}
              onChange={(e) => setMessage(e.target.value.slice(0, 280))}
              rows={2}
              placeholder="أهديك هذه الأبيات لأنها تشبهك…"
              className={`${input} mt-1 resize-none font-poem text-base`}
            />
          </label>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2 text-xs">
          <span className="text-muted">الأجواء:</span>
          {(
            [
              ['rain', 'مطر', CloudRain],
              ['fire', 'نار', Flame],
            ] as const
          ).map(([k, label, Icon]) => (
            <button key={k} onClick={() => toggleFx(k)} aria-pressed={fx.has(k)} className={`chip transition ${fx.has(k) ? '!border-gold text-gold' : 'hover:text-paper'}`}>
              <Icon size={12} /> {label}
            </button>
          ))}
          {take && (
            <>
              <span className="ms-3 text-muted">الصوت:</span>
              <button onClick={() => setUseVoice(true)} aria-pressed={useVoice} className={`chip transition ${useVoice ? '!border-gold text-gold' : 'hover:text-paper'}`}>
                <Mic size={12} /> بصوتك
              </button>
              <button onClick={() => setUseVoice(false)} aria-pressed={!useVoice} className={`chip transition ${!useVoice ? '!border-gold text-gold' : 'hover:text-paper'}`}>
                <Volume2 size={12} /> الإلقاء الآلي
              </button>
            </>
          )}
        </div>

        <div className="mt-5 grid grid-cols-2 gap-1 rounded-full border border-line p-1 text-sm">
          {(
            [
              ['letter', 'رسالة', Mail],
              ['video', 'مقطع للمشاركة', Film],
            ] as const
          ).map(([k, label, Icon]) => (
            <button
              key={k}
              onClick={() => setKind(k)}
              className={`flex items-center justify-center gap-1.5 rounded-full py-2 transition ${kind === k ? 'bg-gold text-ink' : 'text-paper-dim hover:text-paper'}`}
            >
              <Icon size={14} /> {label}
            </button>
          ))}
        </div>

        {kind === 'letter' ? (
          <LetterPanel poem={poem} painting={painting} verses={verses} to={to} from={from} message={message} fx={[...fx]} voice={useVoice && !!take} />
        ) : (
          <VideoPanel
            poem={poem}
            painting={painting}
            verses={verses}
            to={to}
            from={from}
            message={message}
            fx={[...fx]}
            take={useVoice ? take : null}
            speed={speed}
          />
        )}
      </motion.div>
    </motion.div>
  )
}

function LetterPanel({
  poem,
  painting,
  verses,
  to,
  from,
  message,
  fx,
  voice,
}: {
  poem: Poem
  painting: Painting
  verses: Poem['verses']
  to: string
  from: string
  message: string
  fx: Ambience[]
  voice: boolean
}) {
  const [link, setLink] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

  // the link is rebuilt whenever the letter changes, so what is sent is what is shown
  useEffect(() => {
    let live = true
    setCopied(false)
    void letterLink({
      v: 1,
      to: to.trim(),
      from: from.trim(),
      message: message.trim(),
      title: poem.title,
      poet: poem.poet,
      verses: verses.slice(0, 24),
      poem: poem.source === 'library' ? poem.id : undefined,
      painting: painting.id,
      fx,
      date: new Date().toISOString().slice(0, 10),
    }).then((l) => live && setLink(l))
    return () => {
      live = false
    }
  }, [poem, painting.id, verses, to, from, message, fx.join()])

  const note = `${to.trim() ? `إلى ${to.trim()}: ` : ''}رسالة فيها قصيدة ولوحة، افتحها هنا`
  const copy = async () => {
    if (!link) return
    await navigator.clipboard.writeText(link)
    setCopied(true)
  }
  const share = () => link && navigator.share?.({ title: `رسالة: ${poem.title}`, text: note, url: link }).catch(() => {})

  const btn = 'btn-ghost !justify-center !py-2 text-sm'
  return (
    <div className="mt-5">
      <p className="text-sm leading-7 text-paper-dim">
        رسالة على ورق قديم بختم من شمع: يفتحها من تهديه فيرى اللوحة والأبيات ويسمع إلقاءها
        {fx.length ? ' مع صوت ' + fx.map((k) => (k === 'rain' ? 'المطر' : 'النار')).join(' و') : ''}. كل ما فيها محفوظ داخل الرابط نفسه، فلا تمر
        بخوادمنا ولا تنتهي صلاحيتها.
      </p>
      <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <button onClick={copy} disabled={!link} className={btn}>
          {copied ? <Check size={14} className="text-gold" /> : <Copy size={14} />} {copied ? 'نُسخ' : 'نسخ الرابط'}
        </button>
        <a href={link ? `https://wa.me/?text=${encodeURIComponent(`${note}\n${link}`)}` : undefined} target="_blank" rel="noreferrer" className={btn}>
          <MessageCircle size={14} /> واتساب
        </a>
        <a
          href={link ? `mailto:?subject=${encodeURIComponent(`رسالة: ${poem.title}`)}&body=${encodeURIComponent(`${note}\n\n${link}${from.trim() ? `\n\n${from.trim()}` : ''}`)}` : undefined}
          className={btn}
        >
          <Mail size={14} /> بريد
        </a>
        {'share' in navigator ? (
          <button onClick={share} disabled={!link} className={btn}>
            <Share2 size={14} /> مشاركة
          </button>
        ) : (
          <a href={link ?? undefined} target="_blank" rel="noreferrer" className={btn}>
            معاينة
          </a>
        )}
      </div>
      {voice && (
        <p className="mt-3 text-xs leading-6 text-muted">
          صوتك لا يسافر داخل الرابط ولا يُرفع إلى أي مكان. إن أردت أن يسمعه، اصنع «مقطعاً للمشاركة» وأرسله مع الرسالة.
        </p>
      )}
    </div>
  )
}

function VideoPanel({
  poem,
  painting,
  verses,
  to,
  from,
  message,
  fx,
  take,
  speed,
}: {
  poem: Poem
  painting: Painting
  verses: Poem['verses']
  to: string
  from: string
  message: string
  fx: Ambience[]
  take: Take
  speed: number
}) {
  const all = useMemo(formats, [])
  const [format, setFormat] = useState<Format>(all[0])
  const [state, setState] = useState<'idle' | 'making' | 'done' | 'error'>('idle')
  const [progress, setProgress] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [video, setVideo] = useState<(GiftVideo & { url: string }) | null>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const abort = useRef<AbortController | null>(null)

  useEffect(() => () => abort.current?.abort(), [])
  useEffect(() => () => {
    if (video) URL.revokeObjectURL(video.url)
  }, [video])

  if (!canMakeVideo()) {
    return <p className="mt-5 text-sm leading-7 text-paper-dim">متصفحك لا يدعم صنع المقاطع. جرّب كروم أو سفاري أو فايرفوكس بإصدار حديث، أو أرسلها رسالة.</p>
  }

  const make = async () => {
    setState('making')
    setError(null)
    setProgress(0)
    setVideo(null)
    const ctl = new AbortController()
    abort.current = ctl
    try {
      let audio: Blob
      let timeline: Timed[]
      if (take) {
        audio = take.blob
        timeline = take.verses.map((vi, k) => ({ verse: poem.verses[vi], start: take.marks[k] ?? 0 }))
      } else {
        const r = await api.recite(verses.slice(0, 60), speed)
        audio = await (await fetch(r.audio_url)).blob()
        timeline = verses.slice(0, 60).map((verse, k) => {
          const starts = r.segments.filter((s) => s.verse === k).map((s) => s.start)
          return { verse, start: k === 0 ? 0 : starts.length ? Math.min(...starts) : Infinity }
        }).filter((t) => t.start !== Infinity)
      }
      const out = await renderGift(
        {
          format,
          image: `/api/paintings/${encodeURIComponent(painting.id)}/image.jpg`,
          audio,
          timeline,
          title: poem.title,
          poet: poem.poet,
          to: to.trim(),
          from: from.trim(),
          message: message.trim(),
          painting: `${painting.title_ar || painting.title} · ${painting.artist_ar || painting.artist}`,
          fx,
          canvas: canvas.current ?? undefined,
        },
        setProgress,
        ctl.signal,
      )
      setVideo({ ...out, url: URL.createObjectURL(out.blob) })
      setState('done')
    } catch (e) {
      if ((e as Error).name === 'AbortError') {
        setState('idle')
        return
      }
      setError(e instanceof Error ? e.message : 'تعذّر صنع المقطع')
      setState('error')
    }
  }

  const fileName = `${poem.title}-${format.id}`.replace(/[\\/:*?"<>|]/g, '')
  const file = video ? new File([video.blob], `${fileName}.${video.ext}`, { type: video.blob.type }) : null
  const canShareFile = !!file && !!navigator.canShare?.({ files: [file] })
  const share = () => file && navigator.share({ files: [file], title: poem.title }).catch(() => {})

  return (
    <div className="mt-5">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        {all.map((f) => (
          <button
            key={f.id}
            onClick={() => setFormat(f)}
            disabled={state === 'making'}
            aria-pressed={format.id === f.id}
            className={`flex items-center gap-2.5 rounded-xl border px-3 py-2 text-start transition ${format.id === f.id ? 'border-gold bg-gold/10' : 'border-line hover:border-gold/40'}`}
          >
            <span
              className={`shrink-0 rounded-[3px] border ${format.id === f.id ? 'border-gold' : 'border-paper-dim/60'}`}
              style={{ width: (16 * f.w) / Math.max(f.w, f.h), height: (16 * f.h) / Math.max(f.w, f.h) }}
            />
            <span className="min-w-0">
              <span className="block truncate text-sm text-paper">{f.label}</span>
              <span className="block text-[11px] text-muted">{f.hint}</span>
            </span>
          </button>
        ))}
      </div>

      <div className={`mt-4 overflow-hidden rounded-xl bg-black ${state === 'idle' || state === 'error' ? 'hidden' : ''}`}>
        {state === 'done' && video ? (
          <video src={video.url} controls playsInline className="mx-auto max-h-[46vh] w-auto" />
        ) : (
          <canvas ref={canvas} className="mx-auto max-h-[46vh] w-auto max-w-full" />
        )}
      </div>

      {state === 'making' && (
        <div className="mt-3">
          <div className="h-1 overflow-hidden rounded-full bg-line/60">
            <div className="h-full bg-gold transition-[width] duration-300" style={{ width: `${progress * 100}%` }} />
          </div>
          <p className="mt-2 text-xs text-muted">يُصنع المقطع على جهازك بزمنه الحقيقي، فابقَ في هذه الصفحة حتى يكتمل.</p>
        </div>
      )}
      {error && <p className="mt-3 text-sm text-rose">{error}</p>}

      <div className="mt-4 flex flex-wrap gap-2">
        {state === 'making' ? (
          <button onClick={() => abort.current?.abort()} className="btn-ghost !py-2 text-sm">
            إلغاء
          </button>
        ) : state === 'done' && video ? (
          <>
            {canShareFile && (
              <button onClick={share} className="btn-gold !py-2 text-sm">
                <Share2 size={15} /> شارك المقطع
              </button>
            )}
            <a href={video.url} download={`${fileName}.${video.ext}`} className={canShareFile ? 'btn-ghost !py-2 text-sm' : 'btn-gold !py-2 text-sm'}>
              <Download size={15} /> حفظ المقطع
            </a>
            <button onClick={make} className="btn-ghost !py-2 text-sm">
              صنعه من جديد
            </button>
          </>
        ) : (
          <button onClick={make} className="btn-gold !py-2 text-sm">
            <Film size={15} /> {state === 'error' ? 'حاول مجدداً' : 'اصنع المقطع'}
          </button>
        )}
      </div>
      {state === 'done' && video?.ext === 'webm' && (
        <p className="mt-3 text-xs leading-6 text-muted">صُنع المقطع بصيغة WebM لأن متصفحك لا يكتب MP4؛ بعض التطبيقات تقبله وبعضها لا، وكروم أو سفاري يصنعانه MP4.</p>
      )}
    </div>
  )
}
