import { BookOpen, ChevronDown, Loader2, Palette, Wand2 } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useMemo, useState } from 'react'
import { api, type MatchResult, type Painting, type Poem, type Status } from './api'
import { Immersive } from './components/Immersive'
import { MatchView } from './components/MatchView'
import { PoemPicker } from './components/PoemPicker'
import { PoemView } from './components/PoemView'
import { choosePlayer } from './player'
import { useRecitation } from './useRecitation'
import { useVoiceRecorder } from './useVoiceRecorder'

export default function App() {
  const [status, setStatus] = useState<Status | null>(null)
  const [poem, setPoem] = useState<Poem | null>(null)
  const [result, setResult] = useState<MatchResult | null>(null)
  const [painting, setPainting] = useState<Painting | null>(null)
  const [withheld, setWithheld] = useState<string | null>(null)
  const [seen, setSeen] = useState<string[]>([])
  const [matching, setMatching] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [immersive, setImmersive] = useState(false)
  const [pickerOpen, setPickerOpen] = useState(true)
  const rec = useRecitation(poem?.verses ?? null)
  // recite mode: the site's recitation, or the reader's own voice (chosen verses, own rhythm)
  const [mode, setMode] = useState<'listen' | 'record' | 'original'>('listen')
  const [selected, setSelected] = useState<Set<number>>(new Set())
  useEffect(() => setSelected(new Set(poem?.verses.map((_, i) => i) ?? [])), [poem])
  const verseIds = useMemo(() => [...selected].sort((a, b) => a - b), [selected])
  const voice = useVoiceRecorder(verseIds)
  const player = choosePlayer(mode, rec, voice, verseIds[0] ?? 0)
  const changeMode = (m: 'listen' | 'record' | 'original') => {
    if (m !== 'listen') rec.stop()
    if (m !== 'record') voice.reset()
    setMode(m)
  }

  useEffect(() => {
    api.status().then(setStatus).catch(() => setStatus(null))
  }, [])

  const pick = (p: Poem) => {
    setPoem(p)
    if (mode === 'original' && !p.recordings?.length) setMode('listen')
    setPickerOpen(false)
    setResult(null)
    setPainting(null)
    setWithheld(null)
    setSeen([])
    setError(null)
    void match(p, [])
  }

  const match = async (p: Poem, exclude: string[]) => {
    setMatching(true)
    setError(null)
    try {
      const r = await api.match(p.verses, exclude, p.title)
      if ('withheld' in r) {
        setWithheld(r.message)
        return
      }
      setResult(r)
      setPainting(r.painting)
      setSeen([...exclude, r.painting.id])
    } catch (e) {
      setError(e instanceof Error ? e.message : 'تعذّرت المطابقة')
    } finally {
      setMatching(false)
    }
  }

  return (
    <div className="mx-auto min-h-screen max-w-7xl px-5 pb-16">
      <header className="flex flex-wrap items-center justify-between gap-4 py-7">
        <div className="flex items-center gap-3">
          <div className="grid size-11 place-items-center rounded-2xl border border-gold/40 bg-gold/10">
            <Palette size={20} className="text-gold" />
          </div>
          <div>
            <h1 className="font-poem text-3xl leading-none text-paper">
              قصيدة <span className="text-gold">و</span>لوحة
            </h1>
            <p className="mt-1 text-xs text-muted">الشعر العربي يلتقي بروائع الفن العالمي، ويُلقى بصوت</p>
          </div>
        </div>
        {status && (
          <div className="flex flex-wrap gap-2 text-xs">
            <StatusDot ok={!!status.library} label={status.library ? `${status.library.poems.toLocaleString('ar')} قصيدة` : 'لا مكتبة'} />
            <StatusDot ok={status.llm} label={status.llm ? status.vlm_model : 'بدون VLM'} />
            <StatusDot ok={!!status.index} label={status.index ? `${status.index.paintings} لوحة` : 'لا فهرس'} />
          </div>
        )}
      </header>

      <main className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <section className="space-y-4 lg:sticky lg:top-6 lg:self-start">
          {poem && !pickerOpen ? (
            <button
              onClick={() => setPickerOpen(true)}
              className="panel flex w-full items-center justify-between px-5 py-3 text-sm text-paper-dim transition hover:border-gold/50"
            >
              <span className="flex items-center gap-2">
                <BookOpen size={15} className="text-gold" /> اختر قصيدة أخرى
              </span>
              <ChevronDown size={16} />
            </button>
          ) : (
            <PoemPicker library={!!status?.library} onPick={pick} />
          )}
          {poem && <PoemView poem={poem} rec={rec} voice={voice} mode={mode} onMode={changeMode} selected={selected} onSelect={setSelected} />}
        </section>

        <section className="lg:sticky lg:top-6 lg:self-start">
          <AnimatePresence mode="wait">
            {withheld ? (
              <motion.div key="withheld" {...fade} className="panel grid min-h-[60vh] place-items-center p-10 text-center">
                <div className="max-w-md">
                  <p className="font-poem text-3xl leading-relaxed text-gold">صلى الله عليه وسلم</p>
                  <p className="mt-5 font-poem text-xl leading-9 text-paper">{withheld}</p>
                </div>
              </motion.div>
            ) : matching && !result ? (
              <motion.div key="loading" {...fade} className="panel grid min-h-[60vh] place-items-center">
                <div className="text-center">
                  <Loader2 className="mx-auto animate-spin text-gold" size={28} />
                  <p className="mt-4 font-poem text-xl text-paper-dim">نتأمّل القصيدة ونبحث عن لوحتها…</p>
                </div>
              </motion.div>
            ) : result && painting && poem ? (
              <motion.div key="result" {...fade}>
                <MatchView
                  result={result}
                  painting={painting}
                  onSelect={setPainting}
                  onAnother={() => match(poem, seen)}
                  onImmersive={() => setImmersive(true)}
                  busy={matching}
                />
              </motion.div>
            ) : (
              <motion.div key="empty" {...fade} className="panel grid min-h-[60vh] place-items-center p-10 text-center">
                <div className="max-w-sm">
                  <Wand2 className="mx-auto text-gold/70" size={30} />
                  <p className="mt-4 font-poem text-2xl leading-relaxed text-paper">اختر قصيدة، ونجد لها لوحتها</p>
                  <p className="mt-3 text-sm leading-7 text-muted">
                    يقرأ النموذج صور القصيدة ومشاعرها، ثم يتأمل أشهر لوحات العالم ليختار أقربها إلى روحها،
                    ويشرح لك السبب.
                  </p>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
          {error && <p className="mt-3 text-sm text-rose">{error}</p>}
        </section>
      </main>

      <AnimatePresence>
        {immersive && poem && painting && !withheld && (
          <Immersive poem={poem} painting={painting} player={player} onClose={() => setImmersive(false)} />
        )}
      </AnimatePresence>

      <footer className="mt-14 text-center text-xs leading-6 text-muted">
        القصائد من مجموعة{' '}
        <a href="https://huggingface.co/datasets/arbml/ashaar" className="text-paper-dim hover:text-gold" target="_blank">
          أشعار
        </a>
        · اللوحات من{' '}
        <a href="https://commons.wikimedia.org" className="text-paper-dim hover:text-gold" target="_blank">
          ويكيميديا كومنز
        </a>{' '}
        (ملكية عامة) · الإلقاء بنموذج tiny-voca-arabic
      </footer>
    </div>
  )
}

const fade = { initial: { opacity: 0, y: 8 }, animate: { opacity: 1, y: 0 }, exit: { opacity: 0 }, transition: { duration: 0.35 } }

function StatusDot({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className="chip">
      <span className={`size-1.5 rounded-full ${ok ? 'bg-emerald-400' : 'bg-muted'}`} />
      {label}
    </span>
  )
}
