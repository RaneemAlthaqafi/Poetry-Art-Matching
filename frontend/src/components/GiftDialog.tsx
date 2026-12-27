import { Check, ChevronDown, CloudRain, Copy, Download, Eye, Film, Flame, Image as ImageIcon, Loader2, Lock, Mail, Megaphone, MessageCircle, Mic, Pause, Play, RotateCcw, Share2, Square, Trash2, Volume2, VolumeX, X } from 'lucide-react'
import { motion } from 'motion/react'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { Ambience } from '../ambience'
import { api, mark, parseVerses, type Painting, type Poem, type Segment, type VoiceSettings } from '../api'
import { LetterDraft, sealLetter, type Letter } from '../gift/letter'
import { judge, NOBODY, type Recipient } from '../gift/recipient'
import { GiftPreview } from './GiftPreview'
import { RecipientField, RecipientName } from './Recipient'
import { WaxSeal } from './LetterView'
import { arabicDay, deleteVoice, forgetLink, uploadVoice, type StoredVoice } from '../gift/voice'
import { canMakeVideo, formats, prepareVideo, renderGift, type Format, type GiftVideo, type Timed } from '../gift/video'
import { dedicationPath, deleteLink, publishDedication, wall as wallApi, type Published } from '../gift/wall'
import { useVoiceRecorder } from '../useVoiceRecorder'

type Take = ReturnType<typeof useVoiceRecorder>['take']

const DRAFT = 'own-dedication-draft'
const NO_VERSES: number[] = []

/**
 * Gift the poem: as a letter (a link that carries itself) or as a clip sized for where it will be shared,
 * and, only if the sender switches it on, hung in the public dedications as well.
 * Without a poem (`poem` null) the sender writes their own words here, and may record them.
 */
export function GiftDialog({
  poem: given,
  painting,
  verseIds,
  take: givenTake,
  speed,
  voices,
  wall = false,
  publishFirst = false,
  initialRecipient = NOBODY,
  initialText = '',
  onPublished,
  onRecord,
  onClose,
}: {
  poem: Poem | null
  painting: Painting | null
  verseIds: number[]
  take: Take
  speed: number
  voices: VoiceSettings | null
  /** the public dedications are open on this site: offer the switch */
  wall?: boolean
  /** opened from the dedications page: publishing is what the sender came for (still one explicit press) */
  publishFirst?: boolean
  initialRecipient?: Recipient
  initialText?: string
  onPublished?: (p: Published) => void
  /** phone: leave the gift and open the recorder, for a sender who wants their own voice in it */
  onRecord?: () => void
  onClose: () => void
}) {
  const own = !given
  useEffect(() => mark('gift-open'), [])
  // the phone has its own arrangement of the same gift: one question at a time, the rest folded
  const [phone] = useState(() => matchMedia('(max-width: 1023px)').matches)
  // to whom: free words in a private letter; in public a first name alone or a handle (the same
  // name serves both, so moving between private and public keeps what was typed)
  const [recipient, setRecipient] = useState<Recipient>(initialRecipient)
  const to = recipient.name
  const [from, setFrom] = useState('')
  const [message, setMessage] = useState('')
  const [fx, setFx] = useState<Set<Ambience>>(new Set(['rain']))

  // the sender's own words: kept in this tab until published, so a stray tap outside loses nothing
  const [text, setText] = useState(() => initialText || (own ? sessionStorage.getItem(DRAFT) ?? '' : ''))
  useEffect(() => {
    if (own) sessionStorage.setItem(DRAFT, text)
  }, [own, text])
  const ownVerses = useMemo(() => (own ? parseVerses(text).slice(0, 24) : []), [own, text])
  const poem: Poem = useMemo(
    () => given ?? { id: 'own', source: 'custom', title: '', poet: '', era: '', layout: 'lines', verses: ownVerses },
    [given, ownVerses],
  )
  const allIds = useMemo(() => poem.verses.map((_, i) => i), [poem])
  // their voice over their own words: one unbroken take, each line given its share of the time by its length
  const recorder = useVoiceRecorder(own ? allIds : NO_VERSES)
  const ownTake = useMemo<Take>(() => {
    if (!own || !recorder.take || !ownVerses.length) return null
    const weights = ownVerses.map((v) => v.join(' ').length + 8)
    const sum = weights.reduce((a, b) => a + b, 0)
    let t = 0
    const marks = weights.map((w) => {
      const at = t
      t += (w / sum) * recorder.elapsed
      return Math.round(at * 100) / 100
    })
    return { blob: recorder.take.blob, marks, verses: allIds }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [own, recorder.take, ownVerses, allIds])
  const take = own ? ownTake : givenTake

  // the sound of the verses: the reader's own take, the site's recitation, or none (read in silence)
  const [sound, setSound] = useState<'voice' | 'tts' | 'none'>(take ? 'voice' : 'tts')
  const hasOwnTake = !!ownTake
  useEffect(() => {
    if (own) setSound(hasOwnTake ? 'voice' : 'tts')
  }, [own, hasOwnTake])
  const useVoice = sound === 'voice' && !!take

  // own words go on parchment; a painting is hung for them only when asked
  const [ownArt, setOwnArt] = useState<Painting | null>(null)
  const [hanging, setHanging] = useState<'idle' | 'busy' | 'withheld' | 'error'>('idle')
  const hang = async () => {
    if (ownArt) return setOwnArt(null)
    setHanging('busy')
    try {
      const r = await api.match(ownVerses)
      if ('withheld' in r) return setHanging('withheld')
      setOwnArt(r.painting)
      setHanging('idle')
    } catch {
      setHanging('error')
    }
  }

  // what the gift carries: both, or only one of them (no painting at all when the poem may not have one)
  const [content, setContent] = useState<'both' | 'poem' | 'painting'>(painting ? 'both' : 'poem')
  const art = own ? ownArt : content === 'poem' ? null : painting
  const withPoem = own || content !== 'painting'
  const [kindChosen, setKind] = useState<'letter' | 'video'>('letter')
  // private (a link for one person) unless the sender chooses public, or came from the dedications page to publish
  const [pub, setPub] = useState(wall && publishFirst)
  const focused = wall && publishFirst && pub // the composer of the dedications page: only what a public dedication needs
  const kind = focused ? 'letter' : kindChosen
  const [sealInput, setSealInput] = useState('')
  const seal = sealLetter(sealInput, sealLetter(from))
  const summary = [
    own ? (art ? 'مع لوحة' : 'على ورقة قديمة') : { both: 'القصيدة واللوحة', poem: 'القصيدة وحدها', painting: 'اللوحة وحدها' }[content],
    withPoem && !focused ? { voice: 'بصوتك', tts: 'إلقاء آلي', none: 'بلا صوت' }[useVoice ? 'voice' : sound === 'voice' ? 'tts' : sound] : null,
    focused
      ? null
      : fx.size
        ? 'صوت ' + [...fx].map((k) => (k === 'rain' ? 'مطر' : 'نار')).join(' و')
        : 'بلا صوت في الخلفية',
    kind === 'letter' ? `ختم شمع بحرف «${seal}»` : null,
  ]
    .filter(Boolean)
    .join(' · ')

  // the verses the gift carries: those the reader recorded, or those selected on the page
  const ids = !withPoem ? NO_VERSES : useVoice && take ? take.verses : verseIds.length ? verseIds : allIds
  const verses = ids.map((i) => poem.verses[i]).filter(Boolean)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  // desktop: the gift as it will be opened stands beside the form, and the first field is ready to type in
  const [wide] = useState(() => matchMedia('(min-width: 1024px) and (pointer: fine)').matches)
  useEffect(() => {
    if (wide && !own) document.querySelector<HTMLInputElement>('[role=dialog] input')?.focus()
  }, [wide, own])

  const toggleFx = (k: Ambience) => {
    const next = new Set(fx)
    if (next.has(k)) next.delete(k)
    else next.add(k)
    setFx(next)
  }

  const input = 'w-full rounded-xl border border-line bg-ink/60 px-3 py-2 text-sm text-paper outline-none placeholder:text-muted focus:border-gold/60'
  const field = 'mt-1.5 block h-12 w-full rounded-xl border border-line bg-ink/60 px-3.5 text-paper outline-none placeholder:text-muted focus:border-gold/60'
  const heading = own ? 'اكتب إهداءك' : withPoem ? 'أهدِ القصيدة' : 'أهدِ اللوحة'

  const ownBlock = own && (
      <div className="mt-4">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value.slice(0, 2000))}
          rows={4}
          autoFocus={!matchMedia('(pointer: coarse)').matches}
          placeholder="اكتب ما تهديه، كل بيت أو جملة في سطر…"
          aria-label="نص الإهداء"
          className={`${phone ? field : input} scrollbar-thin resize-none font-poem !text-lg leading-9 placeholder:font-sans placeholder:text-sm ${phone ? '!h-auto py-2' : ''}`}
        />
        <div className="mt-1.5 flex flex-wrap items-center gap-2">
          {recorder.state === 'recording' ? (
            <button onClick={recorder.stop} className="btn-ghost min-h-11 !border-rose/60 text-rose">
              <Square size={13} /> أوقف التسجيل · {Math.floor(recorder.elapsed).toLocaleString('ar-EG')} ث
            </button>
          ) : recorder.take ? (
            <>
              <button onClick={recorder.play} className="btn-ghost min-h-11">
                {recorder.state === 'playing' ? <Pause size={14} /> : <Play size={14} className="text-gold" />} {recorder.state === 'playing' ? 'إيقاف' : 'استمع لتسجيلك'}
              </button>
              <button onClick={recorder.reset} className="btn-ghost min-h-11">
                <RotateCcw size={14} /> أعد التسجيل
              </button>
            </>
          ) : (
            <button onClick={recorder.start} disabled={!ownVerses.length} className="btn-ghost min-h-11">
              <Mic size={14} className="text-gold" /> سجّلها بصوتك
            </button>
          )}
          {phone && recorder.state === 'idle' && !recorder.take && <span className="text-xs text-muted">يطلب المتصفح إذن الميكروفون.</span>}
          {recorder.error && <span className="text-xs text-rose">{phone ? 'لم نصل إلى الميكروفون. اسمح به من إعدادات المتصفح ثم حاول.' : recorder.error}</span>}
        </div>
      </div>
  )

  const rows = (
    <>
      {own ? (
        <Row label="اللوحة" stack={phone}>
          <button onClick={hang} disabled={hanging === 'busy' || ownVerses.join('').length < 6} aria-pressed={!!ownArt} className={`chip transition ${ownArt ? '!border-gold text-gold' : 'hover:text-paper'}`}>
            {hanging === 'busy' ? <Loader2 size={12} className="animate-spin" /> : <ImageIcon size={12} />} {ownArt ? `${ownArt.title_ar || ownArt.title} ✕` : 'علِّق لكلماتك لوحة'}
          </button>
          {hanging === 'withheld' && <span className="text-muted">لا تُعلَّق لوحة بجانب ذكر النبي صلى الله عليه وسلم.</span>}
          {hanging === 'error' && <span className="text-rose">تعذّر اختيار لوحة الآن.</span>}
        </Row>
      ) : (
        painting && (
          <Row label="ماذا تهدي؟" stack={phone}>
            {(
              [
                ['both', 'القصيدة واللوحة'],
                ['poem', 'القصيدة وحدها'],
                ['painting', 'اللوحة وحدها'],
              ] as const
            ).map(([k, label]) => (
              <button key={k} onClick={() => setContent(k)} aria-pressed={content === k} className={`chip transition ${content === k ? '!border-gold text-gold' : 'hover:text-paper'}`}>
                {label}
              </button>
            ))}
          </Row>
        )
      )}
      {withPoem && !focused && (
        <Row label="الصوت" stack={phone}>
          {!take && !own && onRecord && (
            <button onClick={onRecord} className="chip transition">
              <Mic size={12} className="text-rose" /> سجّلها بصوتك
            </button>
          )}
          {(
            [
              ...(take ? [['voice', 'بصوتك', Mic] as const] : []),
              ['tts', 'إلقاء آلي', Volume2],
              ['none', 'بلا صوت', VolumeX],
            ] as const
          ).map(([k, label, Icon]) => (
            <button key={k} onClick={() => setSound(k)} aria-pressed={sound === k} className={`chip transition ${sound === k ? '!border-gold text-gold' : 'hover:text-paper'}`}>
              <Icon size={12} /> {label}
            </button>
          ))}
        </Row>
      )}
      {!focused && (
        <Row label="صوت في الخلفية" stack={phone}>
          {(
            [
              ['rain', 'مطر خفيف', CloudRain],
              ['fire', 'نار موقد', Flame],
            ] as const
          ).map(([k, label, Icon]) => (
            <button key={k} onClick={() => toggleFx(k)} aria-pressed={fx.has(k)} className={`chip transition ${fx.has(k) ? '!border-gold text-gold' : 'hover:text-paper'}`}>
              <Icon size={12} /> {label}
            </button>
          ))}
        </Row>
      )}
      {kind === 'letter' && (
        <Row label="ختم الشمع" stack={phone}>
          <WaxSeal letter={seal} className="size-9 shrink-0" />
          <input
            value={sealInput}
            onChange={(e) => setSealInput([...e.target.value.trim()].slice(-1).join(''))}
            placeholder={seal}
            maxLength={2}
            aria-label="الحرف على ختم الرسالة"
            className="block h-10 w-14 rounded-xl border border-line bg-ink/60 px-2 text-center font-poem text-lg text-paper outline-none placeholder:text-muted focus:border-gold/60"
          />
          <span className="min-w-0 flex-1 text-muted">حرف واحد يُطبع على الشمع الأحمر الذي يُغلق الرسالة.</span>
        </Row>
      )}
    </>
  )

  const panel =
    kind === 'letter' ? (
      <LetterPanel
        poem={poem}
        own={own}
        painting={art}
        ids={ids}
        verses={verses}
        to={to}
        recipient={recipient}
        from={from}
        message={message}
        fx={[...fx]}
        seal={seal}
        take={withPoem && useVoice ? take : null}
        recite={withPoem && sound === 'tts'}
        silent={sound === 'none'}
        voices={voices}
        wall={wall}
        pub={pub}
        phone={phone}
        onPublished={(p) => {
          if (own) sessionStorage.removeItem(DRAFT)
          onPublished?.(p)
        }}
      />
    ) : (
      <VideoPanel
        key={content + sound}
        poem={poem}
        painting={art}
        verses={verses}
        to={to}
        from={from}
        message={message}
        fx={[...fx]}
        take={withPoem && useVoice ? take : null}
        silent={sound === 'none'}
        speed={speed}
      />
    )

  // how it arrives: one choice of three, the same words on both screens
  const how = kind === 'video' ? 'video' : pub ? 'public' : 'private'
  const choose = (h: 'private' | 'public' | 'video') => {
    setKind(h === 'video' ? 'video' : 'letter')
    setPub(h === 'public')
  }
  const ways = [
    ['private', 'رسالة خاصّة', 'رابط لمن تهديه وحده', Lock],
    ...(wall ? [['public', 'إهداء عامّ', 'يُعلَّق في صفحة الإهداءات ويقرؤه الجميع', Megaphone] as const] : []),
    ...(focused ? [] : [['video', 'مقطع فيديو', 'تحفظه في جهازك وتنشره حيث تشاء', Film] as const]),
  ] as const
  const subtitle = (
    <>
      {own ? 'كلماتك أنت، على ورقة قديمة مختومة.' : withPoem && `«${poem.title}»`}
      {!own && withPoem && art && ' مع '}
      {!own && art && `لوحة ${art.title_ar || art.title}`}
    </>
  )

  if (phone) {
    const done = (e: React.KeyboardEvent<HTMLInputElement>) => e.key === 'Enter' && e.currentTarget.blur()
    const extras = [from.trim() && `من ${from.trim()}`, message.trim() && 'مع كلمة منك'].filter(Boolean).join(' · ')
    const fromField = (
      <label className="mt-4 block text-sm text-paper-dim">
        اسمك <span className="text-muted">(اختياري)</span>
        <input value={from} onChange={(e) => setFrom(e.target.value.slice(0, 40))} onKeyDown={done} enterKeyHint="done" placeholder="يظهر في آخر الهدية" autoComplete="off" className={field} />
      </label>
    )
    return (
      <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }} className="fixed inset-0 z-50 bg-black/60" role="dialog" aria-modal="true" aria-label={heading}>
        <motion.div
          initial={{ y: 48 }}
          animate={{ y: 0 }}
          transition={{ duration: 0.3, ease: [0.32, 0.72, 0, 1] }}
          className="absolute inset-0 overflow-y-auto overscroll-contain bg-ink-2"
        >
          <div className="pt-safe sticky top-0 z-10 bg-ink-2/95 backdrop-blur">
            <div className="px-safe flex h-14 items-center justify-between gap-3">
              <h2 className="font-poem text-[1.7rem] leading-none text-paper">{heading}</h2>
              <button onClick={onClose} className="-me-2 grid size-11 shrink-0 place-items-center rounded-full text-muted active:bg-ink-3" aria-label="إغلاق">
                <X size={20} />
              </button>
            </div>
          </div>
          <div className="px-safe pb-[max(1.75rem,calc(env(safe-area-inset-bottom)+1rem))]">
            <p className="truncate text-sm text-muted">{subtitle}</p>

            {ownBlock}

            {pub && kind === 'letter' ? (
              <div className="mt-4">
                <RecipientField label="لمن تهديها؟" value={recipient} onChange={setRecipient} />
              </div>
            ) : (
              <label className="mt-4 block text-sm text-paper-dim">
                لمن تهديها؟
                <input
                  value={to}
                  onChange={(e) => setRecipient({ ...recipient, name: e.target.value.slice(0, 40) })}
                  onKeyDown={done}
                  enterKeyHint="done"
                  placeholder="اسم من تهديه"
                  autoComplete="off"
                  className={field}
                />
              </label>
            )}
            {own && fromField}

            {/* everything else already has a good answer: folded, with the answer written on the fold */}
            <div className="mt-5 divide-y divide-line/40 border-y border-line/40">
              {!own && (
                <Fold title="أضف اسمك وكلمة منك" summary={extras || 'اختياري'}>
                  {fromField}
                  <label className="mt-4 block text-sm text-paper-dim">
                    كلمة منك <span className="text-muted">(اختيارية)</span>
                    <textarea
                      value={message}
                      onChange={(e) => setMessage(e.target.value.slice(0, 280))}
                      rows={2}
                      placeholder={withPoem ? 'أهديك هذه الأبيات لأنها تشبهك…' : 'أهديك هذه اللوحة لأنها تشبهك…'}
                      className={`${field} !h-auto resize-none py-2.5 font-poem leading-8`}
                    />
                  </label>
                </Fold>
              )}
              <Fold title="شكل الهدية" summary={summary}>
                <div className="space-y-4 pt-3 text-sm">{rows}</div>
              </Fold>
            </div>

            <div role="radiogroup" aria-label="كيف تصل الهدية" className="mt-5">
              <p className="text-sm text-paper-dim">كيف تصل؟</p>
              {ways.map(([id, title, hint, Icon]) => (
                <button key={id} role="radio" aria-checked={how === id} onClick={() => choose(id)} className="flex min-h-14 w-full items-center gap-3 py-1 text-start">
                  <span className={`grid size-5 shrink-0 place-items-center rounded-full border-2 transition ${how === id ? 'border-gold' : 'border-line'}`}>
                    {how === id && <span className="size-2.5 rounded-full bg-gold" />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className={`block text-[0.95rem] leading-6 ${how === id ? 'text-paper' : 'text-paper-dim'}`}>{title}</span>
                    <span className="block truncate text-xs leading-5 text-muted">{hint}</span>
                  </span>
                  <Icon size={17} className={`shrink-0 ${how === id ? 'text-gold' : 'text-muted'}`} />
                </button>
              ))}
            </div>

            {panel}
          </div>
        </motion.div>
      </motion.div>
    )
  }

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      className="fixed inset-0 z-50 grid place-items-center overflow-y-auto overscroll-contain bg-black/75 p-4 backdrop-blur-sm max-lg:place-items-end max-lg:p-0 max-lg:pt-[max(1rem,env(safe-area-inset-top))]"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={heading}
    >
      <motion.div
        initial={{ y: 16, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        className="panel my-6 w-full min-w-0 max-w-xl !bg-ink-2 p-6 max-lg:my-0 max-lg:max-w-none max-lg:rounded-b-none max-lg:px-5 max-lg:pb-[max(1.5rem,calc(env(safe-area-inset-bottom)+0.75rem))]"
        onClick={(e) => e.stopPropagation()}
      >
        {wide && (
          <GiftPreview
            kind={kind}
            pub={pub}
            to={pub && kind === 'letter' && recipient.kind === 'handle' ? recipient.handle && <RecipientName to={recipient.handle} kind="handle" platform={recipient.platform} /> : to.trim()}
            from={from.trim()}
            message={message.trim()}
            title={verses.length ? poem.title : ''}
            poet={verses.length ? poem.poet : ''}
            verses={verses}
            painting={art}
            seal={seal}
          />
        )}
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <h2 className="font-poem text-3xl text-paper">{heading}</h2>
            <p className="mt-1 truncate text-sm text-muted">{subtitle}</p>
          </div>
          <button onClick={onClose} className="-me-2 -mt-1 grid size-11 shrink-0 place-items-center rounded-full text-muted hover:bg-ink-3 hover:text-paper lg:m-0 lg:size-9" aria-label="إغلاق">
            <X size={18} />
          </button>
        </div>

        {ownBlock}

        {/* 2. to whom */}
        <div className="mt-4 grid grid-cols-2 gap-3">
          {pub && kind === 'letter' ? (
            <div className="col-span-2">
              <RecipientField label="لمن تهديها؟" value={recipient} onChange={setRecipient} />
            </div>
          ) : (
            <label className="text-xs text-paper-dim">
              لمن تهديها؟
              <input value={to} onChange={(e) => setRecipient({ ...recipient, name: e.target.value.slice(0, 40) })} placeholder="اسم من تهديه" className={`${input} mt-1`} />
            </label>
          )}
          <label className={`text-xs text-paper-dim ${pub && kind === 'letter' ? 'col-span-2' : ''}`}>
            اسمك <span className="text-muted">(اختياري)</span>
            <input value={from} onChange={(e) => setFrom(e.target.value.slice(0, 40))} placeholder="يظهر في آخر الهدية" className={`${input} mt-1`} />
          </label>
          {!own && (
            <label className="col-span-2 text-xs text-paper-dim">
              كلمة منك <span className="text-muted">(اختيارية)</span>
              <textarea
                value={message}
                onChange={(e) => setMessage(e.target.value.slice(0, 280))}
                rows={2}
                placeholder={withPoem ? 'أهديك هذه الأبيات لأنها تشبهك…' : 'أهديك هذه اللوحة لأنها تشبهك…'}
                className={`${input} mt-1 resize-none font-poem text-base`}
              />
            </label>
          )}
        </div>

        {/* 3. the rest has good defaults: folded, with what is chosen written on the fold */}
        <details className="group mt-4 rounded-xl border border-line/70">
          <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-2 px-4 py-2 text-xs text-paper-dim">
            <span className="flex min-w-0 items-baseline gap-2">
              <span className="shrink-0 text-paper">شكل الهدية</span>
              <span className="truncate text-[11px] text-muted">{summary}</span>
            </span>
            <ChevronDown size={14} className="shrink-0 transition group-open:rotate-180" />
          </summary>
          <div className="space-y-3 border-t border-line/60 px-4 py-3 text-xs">
            {rows}
          </div>
        </details>

        {/* 4. how it arrives: one choice, in the phone's words; what each means is said under it */}
        {ways.length > 1 && (
          <div className="mt-4">
            <p id="gift-how" className="text-xs text-paper-dim">كيف تصل؟</p>
            <div role="radiogroup" aria-labelledby="gift-how" className={`mt-1.5 grid gap-1 rounded-full bg-ink p-1 ${ways.length === 3 ? 'grid-cols-3' : 'grid-cols-2'}`}>
              {ways.map(([id, title, hint, Icon]) => (
                <button
                  key={id}
                  role="radio"
                  aria-checked={how === id}
                  title={hint}
                  onClick={() => choose(id)}
                  className={`flex h-10 items-center justify-center gap-1.5 whitespace-nowrap rounded-full text-sm transition ${how === id ? 'bg-ink-3 text-paper' : 'text-muted hover:text-paper-dim'}`}
                >
                  <Icon size={15} className={how === id ? 'text-gold' : ''} /> {title}
                </button>
              ))}
            </div>
          </div>
        )}

        {panel}
      </motion.div>
    </motion.div>
  )
}

function LetterPanel({
  poem,
  own,
  painting,
  ids,
  verses,
  to,
  recipient,
  from,
  message,
  fx,
  seal,
  take,
  recite,
  silent,
  voices,
  wall,
  pub,
  phone = false,
  onPublished,
}: {
  poem: Poem
  own: boolean
  painting: Painting | null
  /** which of the poem's verses `verses` are, in the same order */
  ids: number[]
  verses: Poem['verses']
  /** the private letter's recipient, as the sender wrote it */
  to: string
  /** the public dedication's recipient: a first name alone, or a handle */
  recipient: Recipient
  from: string
  message: string
  fx: Ambience[]
  seal: string
  take: Take
  recite: boolean
  silent: boolean
  voices: VoiceSettings | null
  wall: boolean
  pub: boolean
  /** phone: private or public is chosen above, and the one way to send comes first */
  phone?: boolean
  onPublished: (p: Published) => void
}) {
  const [link, setLink] = useState<string | null>(null)
  // your voice: inside the letter (encrypted, kept for a while) or as a file sent beside the link
  const canStore = !!voices?.enabled
  const [carry, setCarry] = useState<'inside' | 'file'>(canStore ? 'inside' : 'file')
  const [consent, setConsent] = useState(false)
  const [stored, setStored] = useState<StoredVoice | null>(null)
  const [storing, setStoring] = useState(false)
  const [storeError, setStoreError] = useState<string | null>(null)
  const [forgetCopied, setForgetCopied] = useState(false)
  const inside = !!take && carry === 'inside'
  // a new take is a new recording: what was stored for the old one no longer belongs to this letter
  useEffect(() => {
    setStored(null)
    setConsent(false)
  }, [take])

  const store = async () => {
    if (!take) return
    setStoring(true)
    setStoreError(null)
    try {
      setStored(await uploadVoice(take.blob))
    } catch (e) {
      setStoreError(e instanceof Error ? e.message : 'تعذّر حفظ التسجيل')
    } finally {
      setStoring(false)
    }
  }
  const forget = async () => {
    if (stored && (await deleteVoice(stored.id, stored.deleteToken))) {
      setStored(null)
      setConsent(false)
    }
  }
  const [copied, setCopied] = useState(false)

  const draft = useRef<LetterDraft>(null)
  draft.current ??= new LetterDraft()
  useEffect(() => () => draft.current?.drop(), [])
  // from here on this link may be with someone: a later change makes another
  const sent = () => {
    if (link) draft.current?.sent()
  }

  // the link is made again whenever the letter changes (after a pause in typing), so what is sent is
  // what is shown; a public dedication needs none
  const first = useRef(true)
  useEffect(() => {
    let live = true
    setCopied(false)
    setLink(null)
    if (pub || (inside && !stored)) return // nothing to send until the voice is stored
    const letter: Letter = {
      v: 1,
      to: to.trim(),
      from: from.trim(),
      message: message.trim(),
      title: verses.length ? poem.title : '',
      poet: verses.length ? poem.poet : '',
      verses: verses.slice(0, 24),
      poem: verses.length && poem.source === 'library' ? poem.id : undefined,
      painting: painting?.id,
      fx,
      date: new Date().toISOString().slice(0, 10),
      seal,
      recite: verses.length ? recite : undefined,
      voice: take && !inside ? true : undefined,
      vo: inside && stored && take ? { id: stored.id, key: stored.key, type: stored.type, exp: stored.expires, marks: take.marks.map((m) => Math.round(m * 100) / 100) } : undefined,
    }
    const wait = window.setTimeout(() => void draft.current?.link(letter).then((l) => live && setLink(l)), first.current ? 0 : 450)
    first.current = false
    return () => {
      live = false
      window.clearTimeout(wait)
    }
  }, [pub, poem, painting?.id, verses, to, from, message, fx.join(), seal, recite, take, inside, stored])

  const what = own ? 'كلمات كُتبت لك' : verses.length && painting ? 'قصيدة ولوحة' : verses.length ? 'قصيدة' : 'لوحة'
  const note = `${to.trim() ? `إلى ${to.trim()}: ` : ''}رسالة فيها ${what}، افتحها هنا`
  const copy = async () => {
    if (!link) return
    await navigator.clipboard.writeText(link)
    setCopied(true)
    mark('gift-sent')
  }
  // your voice travels beside the link as a file (it is never uploaded): one share on a phone
  const voiceFile = take ? new File([take.blob], `إلقائي.${take.blob.type.includes('mp4') ? 'm4a' : 'webm'}`, { type: take.blob.type }) : null
  const canShareVoice = !!voiceFile && !!navigator.canShare?.({ files: [voiceFile] })
  const shareWithVoice = () =>
    link && voiceFile && navigator.share({ files: [voiceFile], title: 'رسالة', text: `${note}\n${link}` }).then(() => mark('gift-sent'), () => {})
  const voiceUrl = useMemo(() => (take ? URL.createObjectURL(take.blob) : null), [take])
  useEffect(() => () => {
    if (voiceUrl) URL.revokeObjectURL(voiceUrl)
  }, [voiceUrl])
  const subject = verses.length && poem.title ? `رسالة: ${poem.title}` : 'رسالة'
  const share = () => link && navigator.share?.({ title: subject, text: note, url: link }).then(() => mark('gift-sent'), () => {})

  // -- hung in public as well, only when the sender says so ----------------------------------------
  const [pubVoice, setPubVoice] = useState(true)
  const [published, setPublished] = useState<Published | null>(null)
  const [publishing, setPublishing] = useState(false)
  const [pubError, setPubError] = useState<string | null>(null)
  const [delCopied, setDelCopied] = useState(false)
  const whom = judge(recipient)
  const missing =
    !verses.length && !message.trim()
      ? own
        ? 'اكتب كلماتك أولاً.'
        : 'اكتب كلمة إهداء لتُنشر مع اللوحة.'
      : whom.ok
        ? null
        : (whom.error ?? whom.todo ?? null)
  const withVoice = !!take && pubVoice
  const publish = async () => {
    if (!whom.ok) return
    setPublishing(true)
    setPubError(null)
    try {
      const fromLibrary = poem.source === 'library' && typeof poem.id === 'number' && verses.length > 0
      const out = await publishDedication(
        {
          to: whom.to,
          to_kind: whom.kind,
          to_platform: whom.platform,
          from: from.trim(),
          message: message.trim(),
          kind: own ? 'own' : 'poem',
          ...(fromLibrary
            ? { poem_id: poem.id as number, verse_ids: ids.slice(0, 24) }
            : { verses: verses.slice(0, 24), title: verses.length ? poem.title : '', poet: verses.length ? poem.poet : '' }),
          painting: painting?.id,
          seal,
          recite: !silent,
          voice_marks: withVoice && take ? take.marks.slice(0, 24).map((m) => Math.round(m * 100) / 100) : undefined,
        },
        withVoice && take ? take.blob : null,
      )
      setPublished(out)
      onPublished(out)
    } catch (e) {
      setPubError(e instanceof Error ? e.message : 'تعذّر النشر الآن')
    } finally {
      setPublishing(false)
    }
  }
  const unpublish = async () => {
    if (!published) return
    try {
      await wallApi.remove(published.dedication.id, published.token)
      setPublished(null)
    } catch {
      setPubError('تعذّر الحذف الآن')
    }
  }
  // a desktop sends by copying the link; the system's share sheet is offered beside it, not instead
  const wide = matchMedia('(min-width: 1024px) and (pointer: fine)').matches
  const canShare = 'share' in navigator && !wide

  const btn = phone
    ? 'flex h-11 items-center justify-center gap-1.5 whitespace-nowrap text-[0.8125rem] text-paper-dim active:text-gold aria-disabled:opacity-40'
    : 'btn-ghost !justify-center !py-2 text-sm max-lg:min-h-11'
  return (
    <div className={phone ? 'mt-3 flex flex-col' : 'mt-2'} onPointerDownCapture={sent} onClickCapture={sent}>
      <p className={`text-xs leading-6 text-muted ${phone ? (pub ? '' : 'order-last mt-3 text-center') : ''}`}>
        {pub ? (
          <>
            يقرؤها كل زائر، وتظهر لمن يبحث عن {recipient.kind === 'handle' ? 'معرّف' : 'اسم'} من تهديه{from.trim() ? '، ومعها اسمك' : ''}. تحذفها متى شئت.
            {take && (
              <>
                {' '}
                {pubVoice ? (
                  <span className="text-paper-dim">
                    وصوتك معها غير مشفّر: يسمعه كل من يفتحها، ويُحذف بعد {(voices?.ttl_days ?? 30).toLocaleString('ar-EG')} يوماً.
                  </span>
                ) : (
                  'تُنشر الكلمات بلا صوتك.'
                )}{' '}
                {!published && (
                  <button onClick={() => setPubVoice(!pubVoice)} className="inline-flex min-h-8 items-center px-1 text-gold underline underline-offset-4">
                    {pubVoice ? 'بلا صوتي' : 'مع صوتي'}
                  </button>
                )}
              </>
            )}
          </>
        ) : (
          <>
            لا يفتحها إلا من معه الرابط: يكسر الختم فيرى {own ? 'كلماتك' : verses.length && painting ? 'اللوحة والأبيات' : verses.length ? 'الأبيات' : 'اللوحة وكلمتك'}
            {take ? (inside ? ' ويسمع صوتك' : '') : verses.length && recite ? ' ويسمع إلقاءها' : ''}. تُحفظ عندنا مشفّرة ومفتاحها في الرابط وحده، فلا نقرؤها.
          </>
        )}
      </p>
      {take && !pub && (
        <div className={`mt-3 rounded-xl bg-gold/5 p-3 ${phone ? '' : 'border border-gold/30'}`}>
          {canStore && (
            <div className="mb-3 flex flex-wrap gap-2 text-xs">
              <button onClick={() => setCarry('inside')} aria-pressed={carry === 'inside'} className={`chip transition ${carry === 'inside' ? '!border-gold text-gold' : 'hover:text-paper'}`}>
                صوتك داخل الرسالة
              </button>
              <button onClick={() => setCarry('file')} aria-pressed={carry === 'file'} className={`chip transition ${carry === 'file' ? '!border-gold text-gold' : 'hover:text-paper'}`}>
                ملف مرفق مع الرابط
              </button>
            </div>
          )}
          {inside ? (
            stored ? (
              <div className="space-y-2 text-xs leading-6 text-paper-dim">
                <p>
                  <Check size={13} className="inline text-gold" /> صوتك في الرسالة، محفوظ مشفّراً حتى {arabicDay(stored.expires)} ثم يُحذف تلقائياً.
                </p>
                <div className="flex flex-wrap gap-2">
                  <button
                    onClick={async () => {
                      await navigator.clipboard.writeText(forgetLink(stored))
                      setForgetCopied(true)
                    }}
                    className="btn-ghost !py-1.5 text-xs"
                  >
                    {forgetCopied ? <Check size={13} className="text-gold" /> : <Copy size={13} />} انسخ رابط الحذف واحتفظ به
                  </button>
                  <button onClick={forget} className="btn-ghost !py-1.5 text-xs text-rose">
                    <Trash2 size={13} /> احذف التسجيل الآن
                  </button>
                </div>
              </div>
            ) : (
              <div className="text-xs leading-6 text-paper-dim">
                <p>
                  ليسمع من تهديه صوتك داخل الرسالة، يُحفظ تسجيلك على خادم الموقع <b className="text-paper">{voices?.ttl_days} يوماً</b> ثم يُحذف تلقائياً.
                  يُشفَّر على جهازك قبل أن يُرسل، ومفتاحه داخل الرسالة وحدها، فلا يسمعه أحد غير من معه الرابط، ولا نحن. لا يُستعمل لأي غرض
                  آخر، ويمكنك حذفه متى شئت.
                </p>
                <label className="mt-2 flex cursor-pointer items-start gap-2 text-paper">
                  <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-1 accent-[#d6b26e]" />
                  أوافق على حفظ تسجيلي مشفّراً {voices?.ttl_days} يوماً ثم حذفه
                </label>
                <button onClick={store} disabled={!consent || storing} className="btn-gold mt-2 !py-2 text-sm">
                  {storing ? <Loader2 size={14} className="animate-spin" /> : <Lock size={14} />} جهّز الرسالة بصوتي
                </button>
                {storeError && <p className="mt-2 text-rose">{storeError}</p>}
              </div>
            )
          ) : (
            <>
              <p className="text-xs leading-6 text-paper-dim">
                صوتك لا يُرفع إلى أي مكان، فهو يُرسل ملفاً مع الرابط.{' '}
                {canShareVoice ? 'شارك الاثنين معاً بضغطة واحدة:' : 'احفظ ملف صوتك وأرفقه مع الرابط في رسالتك:'}
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                {canShareVoice && (
                  <button onClick={shareWithVoice} disabled={!link} className="btn-gold !py-2 text-sm">
                    <Share2 size={14} /> شارك الرسالة مع صوتك
                  </button>
                )}
                {voiceUrl && voiceFile && (
                  <a href={voiceUrl} download={voiceFile.name} className={canShareVoice ? 'btn-ghost !py-2 text-sm' : 'btn-gold !py-2 text-sm'}>
                    <Download size={14} /> حفظ صوتك
                  </a>
                )}
              </div>
            </>
          )}
        </div>
      )}

      {/* the private letter: one clear way to send it, the others beside it */}
      {!pub && !(phone && inside && !stored) && (
        <div className={phone ? `mt-3 grid ${canShare ? 'grid-cols-4' : 'grid-cols-3'} gap-x-1 gap-y-1.5` : 'mt-3 grid grid-cols-3 gap-2'}>
          {canShare ? (
            <button onClick={share} disabled={!link} className={`${phone ? 'col-span-full h-13' : 'col-span-3 h-12'} text-base btn-gold !py-0`}>
              <Share2 size={16} /> أرسل الهدية
            </button>
          ) : (
            <button onClick={copy} disabled={!link} className={`${phone ? 'col-span-full h-13' : 'col-span-3 h-12'} text-base btn-gold !py-0`}>
              {copied ? <Check size={16} /> : <Copy size={16} />} {copied ? 'نُسخ الرابط، أرسله لمن تحب' : 'انسخ رابط الهدية'}
            </button>
          )}
          {canShare && (
            <button onClick={copy} disabled={!link} className={btn}>
              {copied ? <Check size={14} className="text-gold" /> : <Copy size={14} />} {copied ? 'نُسخ' : 'نسخ الرابط'}
            </button>
          )}
          {(phone || !canShare) && (
            <a href={link ?? undefined} target="_blank" rel="noreferrer" className={btn}>
              <Eye size={14} /> عاينها
            </a>
          )}
          <a href={link ? `https://wa.me/?text=${encodeURIComponent(`${note}\n${link}`)}` : undefined} onClick={() => link && mark('gift-sent')} target="_blank" rel="noreferrer" className={btn}>
            <MessageCircle size={14} /> واتساب
          </a>
          <a href={link ? `mailto:?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(`${note}\n\n${link}${from.trim() ? `\n\n${from.trim()}` : ''}`)}` : undefined} onClick={() => link && mark('gift-sent')} className={btn}>
            <Mail size={14} /> بريد
          </a>
        </div>
      )}

      {!pub && wide && 'share' in navigator && (
        <button onClick={share} disabled={!link} className="mx-auto mt-2 block text-xs text-muted underline-offset-4 transition hover:text-gold hover:underline disabled:opacity-40">
          أو شاركها عبر تطبيقات جهازك
        </button>
      )}

      {!phone && !pub && !link && inside && !stored && <p className="mt-2 text-xs text-muted">جهّز الرسالة بصوتك أولاً، أو اختر «ملف مرفق مع الرابط».</p>}

      {/* public: one press, named for what it does */}
      {wall && pub && (
        <div className="mt-3">
          {published ? (
            <div className="space-y-2 rounded-xl border border-gold/40 bg-gold/5 p-3 text-xs leading-6 text-paper-dim">
              <p className="text-sm text-paper">
                <Check size={14} className="inline text-gold" /> عُلِّق إهداؤك في الإهداءات العامة{published.dedication.voice ? ' بصوتك' : ''}.
              </p>
              {published.voiceError && <p className="text-rose">نُشرت الكلمات بلا صوت: {published.voiceError}</p>}
              {painting && !published.dedication.painting && <p>عُلِّق بلا لوحة.</p>}
              <div className="flex flex-wrap gap-2">
                <a href={dedicationPath(published.dedication.id)} target="_blank" rel="noreferrer" className="btn-ghost min-h-11 !py-1.5 text-xs">
                  <Eye size={13} /> شاهده
                </a>
                <button
                  onClick={async () => {
                    await navigator.clipboard.writeText(deleteLink(published))
                    setDelCopied(true)
                  }}
                  className="btn-ghost min-h-11 !py-1.5 text-xs"
                >
                  {delCopied ? <Check size={13} className="text-gold" /> : <Copy size={13} />} انسخ رابط الحذف
                </button>
                <button onClick={unpublish} className="btn-ghost min-h-11 !py-1.5 text-xs text-rose">
                  <Trash2 size={13} /> احذفه
                </button>
              </div>
              {pubError && <p className="text-rose">{pubError}</p>}
            </div>
          ) : (
            <>
              <button onClick={publish} disabled={!!missing || publishing} className={`btn-gold w-full !py-0 text-base ${phone ? 'h-13' : 'h-12'}`}>
                {publishing ? <Loader2 size={16} className="animate-spin" /> : <Megaphone size={16} />} انشرها للجميع
              </button>
              {(pubError || missing) && <p className={`mt-2 text-xs ${pubError ? 'text-rose' : 'text-muted'}`}>{pubError ?? missing}</p>}
            </>
          )}
        </div>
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
  silent,
  speed,
}: {
  poem: Poem
  painting: Painting | null
  verses: Poem['verses']
  to: string
  from: string
  message: string
  fx: Ambience[]
  take: Take
  silent: boolean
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

  const [phase, setPhase] = useState<'voice' | 'render'>('render')
  const startedAt = useRef(0)
  useEffect(() => () => abort.current?.abort(), [])
  useEffect(() => () => {
    if (video) URL.revokeObjectURL(video.url)
  }, [video])

  // everything the clip needs starts loading as soon as this panel opens, while the sender is still
  // choosing a format and writing a word: the recitation, the painting and the encoder
  const imageUrl = painting ? `/api/paintings/${encodeURIComponent(painting.id)}/image.jpg` : null
  const reciteKey = verses.length && !silent && !take ? JSON.stringify([verses.slice(0, 60), speed]) : null
  const recitation = useRef<{ key: string; p: Promise<{ audio: Blob; segments: Segment[] }> } | null>(null)
  const loadRecitation = (key: string) => {
    if (recitation.current?.key !== key) {
      const p = api.recite(verses.slice(0, 60), speed).then(async (r) => ({ audio: await (await fetch(r.audio_url)).blob(), segments: r.segments }))
      p.catch(() => {
        if (recitation.current?.p === p) recitation.current = null // a failed prefetch is retried by the button
      })
      recitation.current = { key, p }
    }
    return recitation.current.p
  }
  useEffect(() => {
    prepareVideo()
    if (imageUrl) void fetch(imageUrl).catch(() => {})
    if (!reciteKey) return
    // typing in the dedication re-renders this panel; wait for the verses to settle before asking
    const t = window.setTimeout(() => void loadRecitation(reciteKey).catch(() => {}), 400)
    return () => window.clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [imageUrl, reciteKey])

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
      let audio: Blob | null = null
      let timeline: Timed[] = []
      let length: number | undefined
      if (!verses.length) {
        // the painting alone: no voice, only the ambience and the dedication
      } else if (silent) {
        // read in silence: each verse stays long enough to be read slowly, longer verses a little longer
        let t = 0
        timeline = verses.slice(0, 40).map((verse) => {
          const start = t
          t += Math.min(9, 3.5 + verse.join(' ').split(/\s+/).length * 0.35)
          return { verse, start }
        })
        length = t
      } else if (take) {
        audio = take.blob
        timeline = take.verses.map((vi, k) => ({ verse: poem.verses[vi], start: take.marks[k] ?? 0 }))
      } else {
        setPhase('voice')
        const r = await loadRecitation(reciteKey!)
        audio = r.audio
        timeline = verses.slice(0, 60).map((verse, k) => {
          const starts = r.segments.filter((s: Segment) => s.verse === k).map((s: Segment) => s.start)
          return { verse, start: k === 0 ? 0 : starts.length ? Math.min(...starts) : Infinity }
        }).filter((t) => t.start !== Infinity)
      }
      setPhase('render')
      startedAt.current = performance.now()
      const out = await renderGift(
        {
          format,
          image: painting ? `/api/paintings/${encodeURIComponent(painting.id)}/image.jpg` : null,
          audio,
          length,
          timeline,
          title: verses.length ? poem.title : '',
          poet: verses.length ? poem.poet : '',
          to: to.trim(),
          from: from.trim(),
          message: message.trim(),
          painting: painting ? `${painting.title_ar || painting.title} · ${painting.artist_ar || painting.artist}` : '',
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

  const fileName = `${verses.length ? poem.title : painting?.title_ar || painting?.title || 'إهداء'}-${format.id}`.replace(/[\\/:*?"<>|]/g, '')
  const file = video ? new File([video.blob], `${fileName}.${video.ext}`, { type: video.blob.type }) : null
  const canShareFile = !!file && !!navigator.canShare?.({ files: [file] })
  const share = () => file && navigator.share({ files: [file], title: verses.length ? poem.title : 'إهداء' }).then(() => mark('gift-sent'), () => {})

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
            {phase === 'voice' ? (
              <div className="h-full w-1/3 animate-pulse rounded-full bg-gold/70" />
            ) : (
              <div className="h-full bg-gold transition-[width] duration-300" style={{ width: `${progress * 100}%` }} />
            )}
          </div>
          <p className="mt-2 flex justify-between gap-3 text-xs text-muted">
            <span>{phase === 'voice' ? 'نُعِدّ الإلقاء…' : progress < 0.02 ? 'نرسم اللوحة ونكتب الأبيات…' : 'يُصنع المقطع على جهازك، فابقَ في هذه الصفحة حتى يكتمل.'}</span>
            {phase === 'render' && <Remaining progress={progress} startedAt={startedAt.current} />}
          </p>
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
            <a href={video.url} download={`${fileName}.${video.ext}`} onClick={() => mark('gift-sent')} className={canShareFile ? 'btn-ghost !py-2 text-sm' : 'btn-gold !py-2 text-sm'}>
              <Download size={15} /> حفظ المقطع
            </a>
            <button onClick={make} className="btn-ghost !py-2 text-sm">
              صنعه من جديد
            </button>
          </>
        ) : (
          <button onClick={make} className="btn-gold !py-2 text-sm max-lg:h-13 max-lg:w-full max-lg:!py-0 max-lg:text-base">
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

/** About how long is left, from the pace so far: a number that counts down reads shorter than a bar. */
function Remaining({ progress, startedAt }: { progress: number; startedAt: number }) {
  if (progress < 0.05 || !startedAt) return null
  const left = Math.max(1, Math.round(((performance.now() - startedAt) / 1000) * ((1 - progress) / progress)))
  return <span className="shrink-0 tabular-nums">{left < 60 ? `${left.toLocaleString('ar-EG')} ث` : `${Math.ceil(left / 60).toLocaleString('ar-EG')} د`}</span>
}

function Row({ label, stack = false, children }: { label: string; stack?: boolean; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className={stack ? 'w-full text-paper-dim' : 'w-24 shrink-0 text-muted'}>{label}</span>
      {children}
    </div>
  )
}

/** A folded part of the phone's gift: its name, and what is chosen now written beside it. */
function Fold({ title, summary, children }: { title: string; summary: string; children: React.ReactNode }) {
  return (
    <details className="group">
      <summary className="flex min-h-13 cursor-pointer list-none items-center gap-3 [&::-webkit-details-marker]:hidden">
        <span className="shrink-0 text-[0.95rem] text-paper">{title}</span>
        <span className="min-w-0 flex-1 truncate text-end text-xs text-muted">{summary}</span>
        <ChevronDown size={16} className="shrink-0 text-muted transition group-open:rotate-180" />
      </summary>
      <div className="pb-4">{children}</div>
    </details>
  )
}
