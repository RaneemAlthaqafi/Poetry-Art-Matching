import { ArrowRight, BookOpen, Check, Copy, Flag, Loader2, Pause, PenLine, Play, Trash2 } from 'lucide-react'
import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { api, preloadPainting, SIZES, type Dedication, type Painting, type Status } from '../api'
import { ago, dedicationLink, dedicationPath, hasReported, markReported, tokenFor, voiceUrl, wall } from '../gift/wall'
import { judge, recipientFromLink, searchOf, searchPath } from '../gift/recipient'
import { arabicDay } from '../gift/voice'
import { goHome, Link, navigate, usePath, WALL } from '../router'
import { useRecitation } from '../useRecitation'
import { LetterPaper, PARCHMENT } from './LetterView'
import { RecipientField, RecipientName } from './Recipient'
import { Wordmark } from './Logo'

const GiftDialog = lazy(() => import('./GiftDialog').then((m) => ({ default: m.GiftDialog })))

const SITE_TITLE = document.title

/** The public dedications: the page itself, or one dedication opened from it. */
export function WallView() {
  usePath()
  const id = /^\/ihdaat\/([\w-]{11})\/?$/.exec(location.pathname)?.[1]
  return id ? <DedicationPage key={id} id={id} /> : <Wall />
}

// ------------------------------------------------------------------------------------------------
function Wall() {
  const path = usePath()
  // what the link asks for: a first name (?q=) or a handle on a network (?k=handle&p=x&q=)
  const asked = recipientFromLink(path.split('#')[0].split('?')[1] ?? '')
  const found = searchOf(asked)
  const key = found ? `${found.kind} ${found.platform} ${found.q}` : ''
  const [who, setWho] = useState(asked)
  const wanted = searchPath(searchOf(who))
  const [items, setItems] = useState<Dedication[] | null>(null)
  const [next, setNext] = useState<number | null>(null)
  const [total, setTotal] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [compose, setCompose] = useState(false)
  const [status, setStatus] = useState<Status | null>(null)

  useEffect(() => {
    document.title = 'الإهداءات · مُعلَّقة'
    api.status().then(setStatus).catch(() => {})
    return () => {
      document.title = SITE_TITLE
    }
  }, [])

  // the name or handle is the address: typing it moves to its own link, one that can be sent to its owner
  useEffect(() => {
    const t = setTimeout(() => navigate(wanted, true), 300)
    return () => clearTimeout(t)
  }, [wanted])

  const ticket = useRef(0)
  useEffect(() => {
    const mine = ++ticket.current
    setBusy(true)
    setError(null)
    wall
      .list(found)
      .then((r) => {
        if (mine !== ticket.current) return
        setItems(r.items)
        setNext(r.next)
        setTotal(r.total)
      })
      .catch((e) => mine === ticket.current && setError(e instanceof Error ? e.message : 'تعذَّر تحميل الإهداءات'))
      .finally(() => mine === ticket.current && setBusy(false))
  }, [key])

  const more = () => {
    if (busy || !next) return
    const mine = ticket.current
    setBusy(true)
    wall
      .list(found, next)
      .then((r) => {
        if (mine !== ticket.current) return
        setItems((old) => [...(old ?? []), ...r.items])
        setNext(r.next)
      })
      .catch(() => {})
      .finally(() => mine === ticket.current && setBusy(false))
  }
  // the next page arrives as the reader nears the end; the button stays for whoever prefers to press
  const sentinel = useRef<HTMLDivElement>(null)
  const moreRef = useRef(more)
  moreRef.current = more
  useEffect(() => {
    const el = sentinel.current
    if (!el || !('IntersectionObserver' in window)) return
    const io = new IntersectionObserver((es) => es.some((e) => e.isIntersecting) && moreRef.current(), { rootMargin: '600px' })
    io.observe(el)
    return () => io.disconnect()
  }, [])

  const closed = status?.wall === false
  const count = total.toLocaleString('ar-EG')
  const whom = found && <RecipientName to={found.q} kind={found.kind} platform={found.platform} />

  return (
    <div className="mx-auto min-h-dvh max-w-6xl">
      <header className="pt-safe sticky top-0 z-30 border-b border-line/50 bg-ink/85 backdrop-blur-xl lg:static lg:border-0 lg:bg-transparent lg:backdrop-blur-none">
        <div className="px-safe flex h-14 items-center justify-between gap-3 lg:h-auto lg:px-5 lg:py-7">
          <Link to="/" className="flex h-11 items-center text-gold" aria-label="مُعلَّقة: الصفحة الرئيسة" onClick={goHome}>
            <Wordmark height={34} />
          </Link>
          <div className="flex items-center gap-2">
            <Link to="/" className="btn-ghost h-11 !py-0 max-lg:hidden">
              <BookOpen size={15} className="text-gold" /> اختر قصيدة
            </Link>
            {!closed && (
              <button onClick={() => setCompose(true)} className="btn-gold h-11 !px-5 !py-0 text-sm max-lg:hidden">
                <PenLine size={15} /> اكتب إهداءك
              </button>
            )}
            <Link to="/" className="flex h-11 items-center gap-1.5 whitespace-nowrap px-1 text-sm text-paper-dim lg:hidden">
              الرئيسة <ArrowRight size={15} className="rotate-180" />
            </Link>
          </div>
        </div>
      </header>

      <main className="px-safe pb-32 lg:px-5 lg:pb-16">
        <h1 className="pt-6 font-poem text-4xl text-paper lg:pt-2 lg:text-5xl">الإهداءات</h1>
        <p className="mt-2 max-w-xl text-sm leading-7 text-paper-dim">
          أبياتٌ أهداها أصحابها وعلَّقوها هنا ليقرأها الجميع. ابحث باسمك الأول أو بمعرِّفك، فلعلَّ أحداً أهداك.
        </p>

        <form
          role="search"
          onSubmit={(e) => {
            e.preventDefault()
            ;(document.activeElement as HTMLElement | null)?.blur()
          }}
          className="mt-4 max-w-xl"
        >
          <RecipientField variant="search" value={who} onChange={setWho} busy={busy && !!items && !!found} />
        </form>

        {found && items && total > 0 && (
          <p className="mt-4 text-sm text-paper-dim">
            {total === 1 ? 'إهداء واحد' : total === 2 ? 'إهداءان' : `${count} ${total <= 10 ? 'إهداءات' : 'إهداءً'}`} إلى «{whom}»
          </p>
        )}

        {error ? (
          <p className="mt-10 text-sm text-rose">{error}</p>
        ) : items === null ? (
          <div className="grid min-h-[40svh] place-items-center">
            <Loader2 className="animate-spin text-gold" />
          </div>
        ) : items.length === 0 ? (
          <div className="mx-auto mt-14 max-w-sm text-center">
            {closed ? (
              <p className="font-poem text-2xl leading-relaxed text-paper">الإهداءات العامة متوقفة الآن.</p>
            ) : found ? (
              <>
                <p className="font-poem text-2xl leading-relaxed text-paper">لم يُهدَ «{whom}» شيءٌ بعد.</p>
                <p className="mt-2 text-sm leading-7 text-muted">كن أول من يهديه أبياتاً، ثم أرسل له رابط هذه الصفحة.</p>
                {!closed && (
                  <button onClick={() => setCompose(true)} className="btn-gold mt-5">
                    <PenLine size={16} /> اكتب أول إهداء
                  </button>
                )}
              </>
            ) : (
              <>
                <p className="font-poem text-2xl leading-relaxed text-paper">الجدار خالٍ، وأول ما يُعلَّق عليه لك.</p>
                <p className="mt-2 text-sm leading-7 text-muted">اختر قصيدة وأهدِها، أو اكتب كلماتك أنت.</p>
              </>
            )}
          </div>
        ) : (
          <div className="mt-6 gap-4 sm:columns-2 lg:columns-3">
            {items.map((d) => (
              <Card key={d.id} d={d} />
            ))}
          </div>
        )}

        <div ref={sentinel} />
        {next && items && items.length > 0 && (
          <div className="mt-4 text-center">
            <button onClick={more} disabled={busy} className="btn-ghost min-h-11">
              {busy && <Loader2 size={14} className="animate-spin" />} إهداءات أقدم
            </button>
          </div>
        )}
        <p className="mt-12 text-center text-xs leading-6 text-muted">
          الإهداءات يكتبها الزوَّار، وتشابُه الأسماء وارد. ما تراه مسيئاً أبلغ عنه من صفحته، وصاحب الإهداء يحذفه متى شاء.
        </p>
      </main>

      {/* on a phone the next step sits under the thumb, as on the poem's screen */}
      <nav aria-label="الإجراءات" className="px-safe pb-safe fixed inset-x-0 bottom-0 z-40 border-t border-line/60 bg-ink/85 pt-3 backdrop-blur-xl lg:hidden">
        <div className="flex items-center gap-2">
          {!closed && (
            <button onClick={() => setCompose(true)} className="btn-gold h-12 min-w-0 flex-1 whitespace-nowrap !px-4 !py-0 text-base">
              <PenLine size={18} className="shrink-0" /> اكتب إهداءك
            </button>
          )}
          <Link to="/" className={`btn-ghost h-12 whitespace-nowrap !px-4 !py-0 text-sm ${closed ? 'flex-1' : 'shrink-0'}`}>
            <BookOpen size={16} /> اختر قصيدة
          </Link>
        </div>
      </nav>

      <Suspense fallback={null}>
        {compose && (
          <GiftDialog
            poem={null}
            painting={null}
            verseIds={[]}
            take={null}
            speed={0.92}
            voices={status?.voices ?? null}
            wall
            publishFirst
            initialRecipient={judge(who).ok ? who : undefined}
            onPublished={(p) => {
              // straight to what they hung, as everyone will see it (the delete button waits there)
              setCompose(false)
              navigate(dedicationPath(p.dedication.id))
            }}
            onClose={() => setCompose(false)}
          />
        )}
      </Suspense>
    </div>
  )
}

/** One dedication on the page: its painting (or parchment when it has none), to whom, the first verses. */
function Card({ d }: { d: Dedication }) {
  const voice = useDedicationVoice(d)
  const [noImage, setNoImage] = useState(false)
  const art = d.painting && !noImage ? d.painting : null
  const lines = d.verses.length ? d.verses : d.message ? d.message.split('\n').slice(0, 3).map((l) => [l]) : []
  return (
    <article
      className={`relative mb-4 break-inside-avoid overflow-hidden rounded-2xl border transition lg:duration-300 lg:hover:-translate-y-0.5 lg:hover:shadow-[0_18px_40px_-18px_rgb(0_0_0/0.9)] ${art ? 'border-line/70 bg-ink-2 hover:border-gold/50' : 'border-[#8a6a3a]/40 hover:border-gold'}`}
      style={art ? undefined : PARCHMENT}
    >
      {art && (
        <img
          src={`/api/paintings/${encodeURIComponent(art)}/w480.webp`}
          alt=""
          loading="lazy"
          decoding="async"
          onError={() => setNoImage(true)}
          className="aspect-[4/3] w-full bg-ink-3 object-cover"
        />
      )}
      <div className="p-4">
        <h2 className={`font-poem text-2xl leading-snug ${art ? 'text-gold' : ''}`}>
          <Link to={dedicationPath(d.id)} className="after:absolute after:inset-0">
            إلى <RecipientName to={d.to} kind={d.to_kind} platform={d.to_platform} />
          </Link>
        </h2>
        <div className={`mt-2 font-poem text-lg leading-9 ${art ? 'text-paper' : ''}`}>
          {lines.map((v, i) => (
            <p key={i} className="line-clamp-3">
              {v.map((h, k) => (
                <span key={k} className="block">
                  {h}
                </span>
              ))}
            </p>
          ))}
          {d.verse_count > d.verses.length && <p className="opacity-50">…</p>}
        </div>
        <div className="mt-3 flex items-end justify-between gap-3">
          <p className={`min-w-0 text-xs leading-5 ${art ? 'text-muted' : 'opacity-70'}`}>
            {d.from && <span className={`block truncate text-sm ${art ? 'text-paper-dim' : ''}`}>من {d.from}</span>}
            <span className="block truncate">
              {d.kind === 'poem' && d.poet ? `${d.poet} · ` : ''}
              {ago(d.created)}
            </span>
          </p>
          {d.voice && voice.state !== 'gone' && (
            <button
              onClick={voice.toggle}
              className={`relative z-10 grid size-11 shrink-0 place-items-center rounded-full transition active:scale-95 ${art ? 'bg-gold text-ink' : 'bg-[#3a2716] text-[#efe1bf]'}`}
              aria-label={voice.state === 'playing' ? 'إيقاف' : d.from ? `استمع بصوت ${d.from}` : 'استمع بصوت صاحب الإهداء'}
            >
              {voice.state === 'loading' ? <Loader2 size={18} className="animate-spin" /> : voice.state === 'playing' ? <Pause size={18} /> : <Play size={18} className="translate-x-px" />}
            </button>
          )}
        </div>
      </div>
    </article>
  )
}

// ------------------------------------------------------------------------------------------------
/** One dedication, opened: the letter's parchment without the envelope, since this one is public. */
function DedicationPage({ id }: { id: string }) {
  const [d, setD] = useState<Dedication | null | undefined>(undefined)
  const [painting, setPainting] = useState<Painting | null>(null)
  usePath() // the delete link's token may arrive after the page is open
  const token = tokenFor(id)
  const [removed, setRemoved] = useState(false)
  const voice = useDedicationVoice(d ?? null)
  const hasVoice = !!d?.voice && voice.state !== 'gone'
  const rec = useRecitation(d && d.recite && d.verses.length && !hasVoice ? d.verses : null)
  const lit = (vi: number, pi: number) => voice.verse === vi || (rec.active?.verse === vi && (rec.active.part === pi || pi < 0))

  useEffect(() => {
    // people's names: this page is for whoever has its link, not for search engines
    const meta = document.createElement('meta')
    meta.name = 'robots'
    meta.content = 'noindex, nofollow'
    document.head.appendChild(meta)
    wall
      .get(id)
      .then((x) => {
        setD(x)
        document.title = `إهداء إلى ${x.to_kind === 'handle' ? '@' : ''}${x.to} · مُعلَّقة`
        if (x.painting)
          api
            .painting(x.painting)
            .then((p) => {
              preloadPainting(p, SIZES.letter)
              setPainting(p)
            })
            .catch(() => {})
      })
      .catch(() => setD(null))
    return () => {
      meta.remove()
      document.title = SITE_TITLE
    }
  }, [id])

  const back = (
    <Link to={WALL} className="flex h-11 items-center gap-1.5 whitespace-nowrap text-sm text-paper-dim hover:text-paper">
      <ArrowRight size={16} /> الإهداءات
    </Link>
  )

  if (d === undefined) return <div className="min-h-dvh" />
  if (d === null || removed)
    return (
      <div className="grid min-h-dvh place-items-center p-8 text-center">
        <div>
          <p className="font-poem text-3xl text-paper">{removed ? 'حُذف إهداؤك' : 'هذا الإهداء غير موجود'}</p>
          <p className="mt-3 text-sm leading-7 text-muted">
            {removed ? 'لم يعد على الصفحة ولا على خادم الموقع، لا كلماته ولا صوته.' : 'لعل صاحبه حذفه، أو حُجب حتى يُراجَع.'}
          </p>
          <Link to={WALL} className="btn-gold mt-6">
            الإهداءات
          </Link>
        </div>
      </div>
    )

  return (
    <div className="min-h-dvh overflow-x-hidden" style={{ background: 'radial-gradient(900px 600px at 50% 30%, #2a2119, #0e0b08)' }}>
      <header className="pt-safe">
        <div className="px-safe mx-auto flex h-14 max-w-2xl items-center justify-between gap-3">
          {back}
          <Link to="/" className="flex h-11 items-center text-gold" aria-label="مُعلَّقة: الصفحة الرئيسة" onClick={goHome}>
            <Wordmark height={30} />
          </Link>
        </div>
      </header>
      <main className="mx-auto max-w-2xl px-4 pt-4 pb-16 sm:pt-8">
        <LetterPaper
          letter={{ to: d.to, from: d.from, message: d.message, title: d.title, poet: d.poet, verses: d.verses, date: new Date(d.created * 1000).toISOString().slice(0, 10), seal: d.seal || undefined }}
          to={d.to_kind === 'handle' ? <RecipientName to={d.to} kind="handle" platform={d.to_platform} /> : undefined}
          painting={painting}
          lit={lit}
        />

        <div className="mt-14 flex flex-wrap items-center justify-center gap-2">
          {hasVoice && (
            <button onClick={voice.toggle} className="btn-gold !py-2.5">
              {voice.state === 'loading' ? <Loader2 size={16} className="animate-spin" /> : voice.state === 'playing' ? <Pause size={16} /> : <Play size={16} />}
              {voice.state === 'playing' ? 'إيقاف' : d.from ? `استمع بصوت ${d.from}` : 'استمع بصوت صاحبه'}
            </button>
          )}
          {!hasVoice && d.recite && d.verses.length > 0 && (
            <button onClick={rec.toggle} disabled={rec.state === 'loading'} className="btn-gold !py-2.5">
              {rec.state === 'loading' ? <Loader2 size={16} className="animate-spin" /> : rec.state === 'playing' ? <Pause size={16} /> : <Play size={16} />}
              {rec.state === 'playing' ? 'إيقاف' : 'استمع للأبيات'}
            </button>
          )}
          <CopyLink id={d.id} />
        </div>
        {d.voice && hasVoice && <p className="mt-4 text-center text-xs leading-6 text-muted">التسجيل الصوتي يبقى حتى {arabicDay(d.voice.expires)} ثم يُحذف، وتبقى الكلمات.</p>}

        {token ? <Owner id={d.id} token={token} onRemoved={() => setRemoved(true)} /> : <Report id={d.id} />}

        <p className="mt-8 text-center text-xs leading-6 text-muted">
          إهداءٌ علَّقه صاحبه في{' '}
          <Link to="/" className="text-gold/80 hover:text-gold">
            مُعلَّقة
          </Link>
          ، حيث لكل قصيدة لوحة تُعلَّق. أهدِ أنت أبياتاً.
        </p>
      </main>
    </div>
  )
}

function CopyLink({ id }: { id: string }) {
  const [copied, setCopied] = useState(false)
  const share = async () => {
    const url = dedicationLink(id)
    if (navigator.share && matchMedia('(pointer: coarse)').matches) return void navigator.share({ url }).catch(() => {})
    await navigator.clipboard.writeText(url)
    setCopied(true)
  }
  return (
    <button onClick={share} className="btn-ghost min-h-11">
      {copied ? <Check size={14} className="text-gold" /> : <Copy size={14} />} {copied ? 'نُسخ الرابط' : 'انسخ رابط الإهداء'}
    </button>
  )
}

/** The sender, back with their delete link or in the browser they published from. */
function Owner({ id, token, onRemoved }: { id: string; token: string; onRemoved: () => void }) {
  const [state, setState] = useState<'idle' | 'ask' | 'busy' | 'error'>('idle')
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    await navigator.clipboard.writeText(`${dedicationLink(id)}#delete=${token}`)
    setCopied(true)
  }
  const remove = async () => {
    setState('busy')
    try {
      await wall.remove(id, token)
      onRemoved()
    } catch {
      setState('error')
    }
  }
  return (
    <div className="mx-auto mt-8 max-w-md rounded-2xl border border-line/70 bg-ink-2/70 p-4 text-center">
      <p className="text-sm leading-7 text-paper-dim">هذا إهداؤك، وهو منشور للجميع. تحذفه متى شئت من هذا المتصفح، أو برابط الحذف من أي جهاز.</p>
      {state === 'error' && <p className="mt-1 text-xs text-rose">تعذَّر الحذف: لعل رابط الحذف لم يُنسخ كاملاً.</p>}
      <div className="mt-3 flex flex-wrap justify-center gap-2">
        {state === 'ask' || state === 'busy' ? (
          <>
            <button onClick={remove} disabled={state === 'busy'} className="btn-ghost min-h-11 !border-rose/60 text-rose">
              {state === 'busy' ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />} نعم، احذفه نهائياً
            </button>
            <button onClick={() => setState('idle')} disabled={state === 'busy'} className="btn-ghost min-h-11">
              تراجع
            </button>
          </>
        ) : (
          <>
            <button onClick={() => setState('ask')} className="btn-ghost min-h-11">
              <Trash2 size={14} /> احذف إهدائي
            </button>
            <button onClick={copy} className="btn-ghost min-h-11" title="يفتح هذه الصفحة بزر الحذف من أي جهاز">
              {copied ? <Check size={14} className="text-gold" /> : <Copy size={14} />} {copied ? 'نُسخ رابط الحذف' : 'انسخ رابط الحذف'}
            </button>
          </>
        )}
      </div>
    </div>
  )
}

function Report({ id }: { id: string }) {
  const [state, setState] = useState<'idle' | 'ask' | 'busy' | 'done' | 'error'>(() => (hasReported(id) ? 'done' : 'idle'))
  const send = async () => {
    setState('busy')
    try {
      await wall.report(id)
      markReported(id)
      setState('done')
    } catch {
      setState('error')
    }
  }
  return (
    <div className="mt-8 flex min-h-11 flex-wrap items-center justify-center gap-2 text-center text-xs text-muted">
      {state === 'done' ? (
        <p>وصل بلاغك، شكراً. يُحجب الإهداء للمراجعة إن تكرر البلاغ عنه.</p>
      ) : state === 'ask' || state === 'busy' ? (
        <>
          <span className="text-paper-dim">أفيه إساءة أو ما لا يصح نشره؟</span>
          <button onClick={send} disabled={state === 'busy'} className="btn-ghost min-h-11 !border-rose/60 text-rose">
            {state === 'busy' && <Loader2 size={13} className="animate-spin" />} نعم، أبلغ عنه
          </button>
          <button onClick={() => setState('idle')} className="btn-ghost min-h-11">
            تراجع
          </button>
        </>
      ) : (
        <button onClick={() => setState('ask')} className="flex min-h-11 items-center gap-1.5 px-3 hover:text-paper-dim">
          <Flag size={13} /> {state === 'error' ? 'تعذَّر الإبلاغ، حاول مجدداً' : 'إبلاغ عن هذا الإهداء'}
        </button>
      )}
    </div>
  )
}

// one voice at a time across the page: starting one quiets the other
let sounding: HTMLAudioElement | null = null

/** A public voice, streamed when its button is first pressed; each verse lights as it is heard. */
function useDedicationVoice(d: Dedication | null) {
  const [state, setState] = useState<'idle' | 'loading' | 'playing' | 'gone'>('idle')
  const [verse, setVerse] = useState<number | null>(null)
  const el = useRef<HTMLAudioElement | null>(null)
  const id = d?.id
  useEffect(
    () => () => {
      el.current?.pause()
      el.current = null
    },
    [id],
  )
  const toggle = () => {
    if (!d?.voice) return
    let a = el.current
    if (!a) {
      const marks = d.voice.marks
      const made = new Audio(voiceUrl(d.id))
      made.onplaying = () => setState('playing')
      made.onpause = () => setState('idle')
      made.onended = () => {
        setVerse(null)
        setState('idle')
      }
      made.onerror = () => setState('gone')
      made.ontimeupdate = () => {
        if (marks.length < 2) return
        let i = 0
        while (i + 1 < marks.length && made.currentTime >= marks[i + 1]) i++
        setVerse(i)
      }
      el.current = a = made
    }
    if (a.paused) {
      if (sounding && sounding !== a) sounding.pause()
      sounding = a
      setState('loading')
      a.play().catch(() => setState((s) => (s === 'loading' ? 'gone' : s)))
    } else a.pause()
  }
  return { state, verse: state === 'playing' ? verse : null, toggle }
}

