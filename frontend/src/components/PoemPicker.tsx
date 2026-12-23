import { BookOpen, ChevronLeft, ChevronRight, Dices, Feather, Gift, Image, Loader2, PenLine, Search, X } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { api, parseVerses, type Poem, type PoemSummary, type Poet } from '../api'

type Tab = 'diwan' | 'samples' | 'write'

/** `bare`: inside a sheet that is already a surface, so no panel of its own. */
export function PoemPicker({
  library,
  onPick,
  onDedicate,
  bare = false,
  mobile = false,
}: {
  library: boolean
  onPick: (p: Poem) => void
  /** dedicate the visitor's own words as they are, without a painting */
  onDedicate?: (text: string) => void
  bare?: boolean
  /** phone: one thing to do first (search), the famous poems under it, and the two other ways as named rows */
  mobile?: boolean
}) {
  const [tab, setTab] = useState<Tab>(library ? 'diwan' : 'samples')
  useEffect(() => setTab(library ? 'diwan' : 'samples'), [library])
  // the visitor's own words live here, so they survive a look at the other tabs, and a search that
  // found nothing can hand over what was typed
  const [own, setOwn] = useState('')
  const write = (text: string) => {
    setOwn(text)
    setTab('write')
  }

  const tabs: { id: Tab; label: string; icon: typeof Search }[] = [
    { id: 'diwan', label: 'المكتبة', icon: BookOpen },
    { id: 'samples', label: 'بأصوات حقيقية', icon: Feather },
    { id: 'write', label: 'قصيدتك', icon: PenLine },
  ]

  if (mobile && library)
    return (
      <div className={bare ? 'pb-2' : ''}>
        {tab !== 'diwan' && (
          <button onClick={() => setTab('diwan')} className="-ms-1 mb-2 flex h-11 items-center gap-1 whitespace-nowrap pe-3 text-sm text-paper-dim active:text-paper">
            <ChevronRight size={17} className="text-gold" /> رجوع إلى البحث
          </button>
        )}
        {tab === 'diwan' && (
          <DiwanTab
            enabled
            mobile
            onPick={onPick}
            onWrite={write}
            more={
              <div className="mt-5 divide-y divide-line/40 border-t border-line/40 short:mt-3">
                <Way icon={<Feather size={18} />} title="مختارات بأصوات حقيقية" hint="محمود درويش، نزار قباني، الجواهري، وغيرهم" onClick={() => setTab('samples')} />
                <Way icon={<PenLine size={18} />} title="اكتب قصيدتك أو كلماتك" hint="نعلّق لها لوحة، أو تهديها كما هي" onClick={() => setTab('write')} />
              </div>
            }
          />
        )}
        {tab === 'samples' && <SamplesTab onPick={onPick} />}
        {tab === 'write' && <WriteTab text={own} onText={setOwn} onPick={onPick} onDedicate={onDedicate} mobile />}
      </div>
    )

  return (
    <div className={bare ? 'pb-2' : mobile ? '' : 'panel p-4'}>
      <div role="tablist" className="mb-4 flex gap-1 rounded-full bg-ink p-1">
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={`flex min-h-10 flex-1 items-center justify-center gap-1.5 whitespace-nowrap rounded-full py-2 text-sm transition ${
              tab === t.id ? 'bg-ink-3 text-paper' : 'text-muted hover:text-paper-dim'
            }`}
          >
            <t.icon size={15} />
            {t.label}
          </button>
        ))}
      </div>
      {tab === 'diwan' && <DiwanTab enabled={library} onPick={onPick} onWrite={write} />}
      {tab === 'samples' && <SamplesTab onPick={onPick} />}
      {tab === 'write' && <WriteTab text={own} onText={setOwn} onPick={onPick} onDedicate={onDedicate} />}
    </div>
  )
}

function Way({ icon, title, hint, onClick }: { icon: ReactNode; title: string; hint: string; onClick: () => void }) {
  return (
    <button onClick={onClick} className="flex min-h-16 w-full items-center gap-3 py-2 text-start active:bg-ink-3 short:min-h-14 short:py-1.5">
      <span className="grid size-10 shrink-0 place-items-center rounded-full bg-ink-3 text-gold">{icon}</span>
      <span className="min-w-0 flex-1">
        <span className="block text-[0.95rem] text-paper">{title}</span>
        <span className="block truncate text-xs text-muted">{hint}</span>
      </span>
      <ChevronLeft size={16} className="shrink-0 text-muted" />
    </button>
  )
}

const STARTERS = ['قفا نبك', 'الخيل والليل', 'أضحى التنائي', 'أراك عصي الدمع', 'إذا الشعب يوما أراد الحياة', 'على هذه الأرض', 'قارئة الفنجان', 'يا دجلة الخير']

function DiwanTab({
  enabled,
  onPick,
  onWrite,
  mobile = false,
  more,
}: {
  enabled: boolean
  onPick: (p: Poem) => void
  /** nothing found: what was typed may be the visitor's own words */
  onWrite?: (text: string) => void
  mobile?: boolean
  more?: ReactNode
}) {
  const [q, setQ] = useState('')
  const [where, setWhere] = useState<'all' | 'titles' | 'verses'>('all')
  const [results, setResults] = useState<PoemSummary[] | null>(null)
  const [poets, setPoets] = useState<Poet[]>([])
  const [poet, setPoet] = useState<Poet | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [eras, setEras] = useState<{ id: number; name: string }[]>([])
  const [era, setEra] = useState<number | undefined>()
  const list = useRef<HTMLUListElement>(null)
  // keyboard: the arrows walk the results, and up from the first returns to the search box
  const walk = (e: KeyboardEvent<HTMLUListElement>) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    const all = [...e.currentTarget.querySelectorAll('button')]
    const at = all.indexOf(document.activeElement as HTMLButtonElement)
    if (at < 0) return
    e.preventDefault()
    const to = all[at + (e.key === 'ArrowDown' ? 1 : -1)]
    if (to) to.focus()
    else if (e.key === 'ArrowUp') e.currentTarget.closest('.space-y-3')?.querySelector('input')?.focus()
  }

  useEffect(() => {
    if (enabled) api.eras().then(setEras).catch(() => {})
  }, [enabled])

  // search as the reader types; a poet's exact name opens that poet's poems directly
  const ticket = useRef(0)
  useEffect(() => {
    const query = q.trim()
    const mine = ++ticket.current
    if (query.length < 2) {
      setResults(null)
      setPoets([])
      setPoet(null)
      return
    }
    const t = setTimeout(async () => {
      setBusy('search')
      setError(null)
      try {
        const r = await api.search(query, where)
        if (mine !== ticket.current) return
        setPoets(r.poets)
        const exact = r.poets.find((x) => x.exact)
        if (exact) {
          const pp = await api.poetPoems(exact.id)
          if (mine !== ticket.current) return
          setPoet(exact)
          setResults(pp.poems)
        } else {
          setPoet(null)
          setResults(r.poems)
        }
      } catch (e) {
        if (mine === ticket.current) setError(e instanceof Error ? e.message : 'تعذّر الاتصال بمكتبة الشعر')
      } finally {
        if (mine === ticket.current) setBusy(null)
      }
    }, 280)
    return () => clearTimeout(t)
  }, [q, where])

  if (!enabled)
    return (
      <p className="text-sm leading-7 text-paper-dim">
        مكتبة الشعر لم تُبنَ بعد على الخادم. شغّل{' '}
        <span className="font-mono text-gold">python -m app.poetry.build_library</span> داخل مجلد backend، وحتى
        ذلك الحين جرّب المختارات أو اكتب قصيدتك.
      </p>
    )

  const run = async (fn: () => Promise<void>, tag: string) => {
    setBusy(tag)
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'تعذّر الاتصال بمكتبة الشعر')
    } finally {
      setBusy(null)
    }
  }

  const eraSelect = (cls: string) => (
    <select value={era ?? ''} onChange={(e) => setEra(e.target.value ? Number(e.target.value) : undefined)} aria-label="العصر" className={cls}>
      <option value="">من كل العصور</option>
      {eras.map((e) => (
        <option key={e.id} value={e.id}>
          {e.name}
        </option>
      ))}
    </select>
  )
  const scopes =
    q &&
    (['all', 'titles', 'verses'] as const).map((w) => (
      <button key={w} onClick={() => setWhere(w)} className={`chip ${where === w ? 'border-gold/60 text-gold' : ''}`}>
        {{ all: 'الكل', titles: 'العناوين', verses: 'الأبيات' }[w]}
      </button>
    ))

  return (
    <div className="space-y-3">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (mobile) (document.activeElement as HTMLElement | null)?.blur()
        }}
        role="search"
        className={`flex items-center gap-2 rounded-full border bg-ink px-4 focus-within:border-gold/60 ${mobile ? 'border-gold/40' : 'border-line'}`}
      >
        <Search size={16} className="text-muted" />
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            // keyboard: down (or Enter) steps from the box into what was found
            if (!mobile && (e.key === 'ArrowDown' || e.key === 'Enter') && results?.length) {
              e.preventDefault()
              list.current?.querySelector('button')?.focus()
            }
          }}
          placeholder="ابحث عن قصيدة، بيت، أو شاعر…"
          aria-label="ابحث في مكتبة الشعر"
          enterKeyHint="search"
          className={`w-full min-w-0 bg-transparent text-sm outline-none placeholder:text-muted lg:py-2.5 ${mobile ? 'h-13' : 'py-3'}`}
        />
        {busy === 'search' ? (
          <Loader2 size={16} className="animate-spin text-gold" />
        ) : (
          q && (
            <button type="button" onClick={() => setQ('')} className="-me-2 grid size-10 shrink-0 place-items-center text-muted hover:text-paper lg:size-auto lg:me-0" aria-label="مسح البحث">
              <X size={15} />
            </button>
          )
        )}
      </form>
      {mobile ? (
        q && <div className="flex flex-wrap items-center gap-2 text-xs">{scopes}</div>
      ) : (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {scopes}
          {eraSelect('rounded-full border border-line bg-ink px-2 py-0.5 text-paper-dim outline-none max-lg:min-h-9 max-lg:px-3')}
          <button
            className="btn-ghost ms-auto whitespace-nowrap !py-1 max-lg:min-h-9"
            disabled={!!busy}
            onClick={() => run(async () => onPick(await api.random(era)), 'random')}
          >
            {busy === 'random' ? <Loader2 size={14} className="animate-spin" /> : <Dices size={14} />}
            فاجئني بقصيدة
          </button>
        </div>
      )}
      {error && <p className="text-sm text-rose">{error}</p>}
      {!results && !q && (
        <div className="pt-1">
          <p className="mb-2 text-xs text-muted">{mobile ? 'أو ابدأ بإحدى الروائع' : 'ابدأ بإحدى الروائع'}</p>
          <div className="flex flex-wrap gap-1.5">
            {(mobile ? STARTERS.slice(0, 5) : STARTERS).map((s) => (
              <button
                key={s}
                disabled={!!busy}
                onClick={() =>
                  run(async () => {
                    const top = (await api.search(s, 'all')).poems[0]
                    if (top) onPick(await api.poem(top.id))
                  }, `starter-${s}`)
                }
                className="chip font-poem !text-sm transition hover:border-gold/60 hover:text-paper"
              >
                {busy === `starter-${s}` && <Loader2 size={11} className="animate-spin" />}
                {s}
              </button>
            ))}
          </div>
          {mobile && (
            <div className="mt-5 flex items-center gap-1 short:mt-3">
              <button
                className="flex h-12 min-w-0 flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-full border border-line text-[0.95rem] text-paper active:border-gold/60 disabled:opacity-50"
                disabled={!!busy}
                onClick={() => run(async () => onPick(await api.random(era)), 'random')}
              >
                {busy === 'random' ? <Loader2 size={17} className="animate-spin text-gold" /> : <Dices size={17} className="text-gold" />}
                فاجئني بقصيدة
              </button>
              {eraSelect('h-12 max-w-[42%] shrink-0 rounded-full bg-transparent px-2 text-sm text-paper-dim outline-none')}
            </div>
          )}
          {more}
        </div>
      )}
      {poets.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-muted">شعراء:</span>
          {poets.slice(0, 8).map((pt) => (
            <button
              key={pt.id}
              disabled={!!busy}
              onClick={() =>
                run(async () => {
                  setPoet(pt)
                  setResults((await api.poetPoems(pt.id)).poems)
                }, `poet-${pt.id}`)
              }
              className={`chip transition hover:border-gold/60 hover:text-paper ${poet?.id === pt.id ? 'border-gold/60 text-gold' : ''}`}
            >
              {busy === `poet-${pt.id}` && <Loader2 size={11} className="animate-spin" />}
              {pt.name}
              {pt.era && <span className="text-muted">· {pt.era}</span>}
            </button>
          ))}
        </div>
      )}
      {poet && <p className="text-xs text-muted">قصائد {poet.name}</p>}
      {results && (
        <ul ref={list} onKeyDown={walk} className="scrollbar-thin space-y-1 lg:max-h-80 lg:overflow-y-auto lg:pe-1">
          {results.length === 0 && (
            <li className="py-6 text-center text-sm text-muted">
              <p>لا نتائج في المكتبة</p>
              {onWrite && poets.length === 0 && (
                <button onClick={() => onWrite(q.trim())} className="btn-ghost mt-3 min-h-11">
                  <PenLine size={15} className="text-gold" /> هذه كلماتك؟ علّق لها لوحة
                </button>
              )}
            </li>
          )}
          {results.map((r) => (
            <li key={r.id}>
              <button
                disabled={!!busy}
                onClick={() => run(async () => onPick(await api.poem(r.id)), `poem-${r.id}`)}
                className="w-full rounded-xl px-3 py-2.5 text-start transition hover:bg-ink-3 active:bg-ink-3"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-poem text-lg text-paper">{r.title}</span>
                  {busy === `poem-${r.id}` && <Loader2 size={14} className="animate-spin text-gold" />}
                </div>
                <div className="text-xs text-muted">
                  {r.poet} · {r.era}
                  {r.meter ? ` · ${r.meter}` : ''}
                </div>
                {r.excerpt && <p className="mt-1 line-clamp-1 font-poem text-sm text-paper-dim">{r.excerpt}</p>}
              </button>
            </li>
          ))}
          {/* a sentence that found only a stray poem or two is likely the visitor's own */}
          {onWrite && !poet && results.length > 0 && results.length <= 3 && q.trim().split(/\s+/).length >= 3 && (
            <li className="pt-3 pb-1 text-center">
              <button onClick={() => onWrite(q.trim())} className="btn-ghost min-h-11">
                <PenLine size={15} className="text-gold" /> أم هذه كلماتك أنت؟ علّق لها لوحة
              </button>
            </li>
          )}
        </ul>
      )}
    </div>
  )
}

function SamplesTab({ onPick }: { onPick: (p: Poem) => void }) {
  const [samples, setSamples] = useState<Poem[]>([])
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    api.samples().then(setSamples).catch(() => {}).finally(() => setLoading(false))
  }, [])
  // a short first screen (a long list reads as a chore), the rest one tap away
  const [kind, setKind] = useState<'all' | 'sung' | 'poet' | 'recited'>('all')
  const [all, setAll] = useState(false)
  const kinds = [
    ['all', 'الكل'],
    ['recited', 'إلقاء'],
    ['poet', 'بصوت الشاعر'],
    ['sung', 'مغنّاة'],
  ] as const
  // the recited classics lead, then the poets' own voices, then the sung ones (the order within each is kept)
  const rank = (p: Poem) => ({ recited: 0, poet: 1, sung: 2 })[p.recordings?.[0]?.kind as 'poet' | 'recited' | 'sung'] ?? 3
  const list = samples.filter((p) => kind === 'all' || p.recordings?.[0]?.kind === kind).sort((a, b) => rank(a) - rank(b))
  const shown = all ? list : list.slice(0, 8)
  return (
    <>
    {loading && matchMedia('(min-width: 1024px)').matches && (
      <p className="flex items-center justify-center gap-2 py-8 text-sm text-muted" role="status">
        <Loader2 size={15} className="animate-spin text-gold" /> نُحضر المختارات…
      </p>
    )}
    {samples.some((p) => p.recordings?.length) && (
      <div className="mb-2 flex flex-wrap gap-1.5">
        {kinds.map(([id, label]) => (
          <button
            key={id}
            onClick={() => { setKind(id); setAll(false) }}
            className={`whitespace-nowrap rounded-full border px-3 py-1 text-xs transition max-lg:min-h-9 max-lg:px-3.5 ${kind === id ? 'border-gold/60 bg-gold/10 text-gold' : 'border-line text-paper-dim hover:text-paper'}`}
          >
            {label}
          </button>
        ))}
      </div>
    )}
    <ul className="space-y-1">
      {shown.map((p) => (
        <li key={p.id}>
          <button onClick={() => onPick(p)} className="w-full rounded-xl px-3 py-2.5 text-start transition hover:bg-ink-3 active:bg-ink-3">
            <div className="font-poem text-lg text-paper">{p.title}</div>
            <div className="text-xs text-muted">
              {p.poet} · {p.era}
              {p.recordings?.[0] && (
                <span className="text-gold/80">
                  {' '}· {p.recordings[0].kind === 'sung' ? 'غناء' : 'بصوت'} {p.recordings[0].performer}
                </span>
              )}
            </div>
          </button>
        </li>
      ))}
    </ul>
    {list.length > shown.length && (
      <button onClick={() => setAll(true)} className="btn-ghost mt-2 w-full">
        عرض الكل ({list.length.toLocaleString('ar-EG')})
      </button>
    )}
    </>
  )
}

function WriteTab({
  text,
  onText,
  onPick,
  onDedicate,
  mobile = false,
}: {
  text: string
  onText: (t: string) => void
  onPick: (p: Poem) => void
  onDedicate?: (text: string) => void
  mobile?: boolean
}) {
  const verses = parseVerses(text)
  // ready to type on arrival, the caret after whatever was brought along (a layout effect: on a
  // phone the keyboard only rises while the tap that led here is still being handled)
  const box = useRef<HTMLTextAreaElement>(null)
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    el.focus()
    el.setSelectionRange(el.value.length, el.value.length)
  }, [])
  return (
    <div className="space-y-3">
      <textarea
        ref={box}
        value={text}
        onChange={(e) => onText(e.target.value)}
        rows={mobile ? 5 : 7}
        placeholder={'قصيدتك أو كلماتك: كل بيت في سطر، وبين الشطرين ... \nمثال:\nأضحى التنائي بديلاً من تدانينا ... وناب عن طيب لقيانا تجافينا'}
        className="scrollbar-thin w-full resize-none rounded-xl border border-line bg-ink p-3 font-poem text-lg leading-9 outline-none placeholder:font-sans placeholder:text-sm placeholder:text-muted focus:border-gold/60"
      />
      <button
        className="btn-gold min-h-11 w-full !py-2.5 text-sm"
        disabled={!verses.length}
        onClick={() =>
          onPick({
            id: 'custom',
            source: 'custom',
            title: 'قصيدتي',
            poet: '',
            era: '',
            layout: verses.some((v) => v.length === 2) ? 'hemistichs' : 'lines',
            verses,
          })
        }
      >
        <Image size={15} /> علِّق لها لوحة
      </button>
      {onDedicate && (
        <button className="btn-ghost min-h-11 w-full" disabled={!verses.length} onClick={() => onDedicate(text)}>
          <Gift size={15} className="text-gold" /> أهدِها كما هي، بلا لوحة
        </button>
      )}
    </div>
  )
}
