import { ChevronDown } from 'lucide-react'
import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react'
import { createPortal } from 'react-dom'
import { api, type Explanation, type Poem, type WordNote } from '../api'

/** What the classical commentators say of this poem, or null: most poems have nothing, and say nothing. */
export function useExplanation(poem: Poem | null): Explanation | null {
  const id = typeof poem?.id === 'number' ? poem.id : null
  const [got, setGot] = useState<{ id: number; is: Explanation } | null>(null)
  useEffect(() => {
    if (id === null) return
    let live = true
    api.explain(id).then(
      (is) => live && setGot({ id, is }),
      () => {}, // an extra: the poem reads the same without it
    )
    return () => {
      live = false
    }
  }, [id])
  return got && got.id === id ? got.is : null
}

type Open = { note: WordNote; at: HTMLElement }

/** The words of the poem that carry a note, and the one small card they share. */
export function useWordNotes(explanation: Explanation | null) {
  const [open, setOpen] = useState<Open | null>(null)
  const close = useCallback(() => setOpen(null), [])
  useEffect(() => setOpen(null), [explanation])

  /** `part` is null when the verse is written on one line, its hemistichs joined. */
  const words = (text: string, verse: number, part: number | null, parts: string[]) => {
    const notes = explanation?.words.filter((n) => n.v === verse && (part === null || n.h === part))
    if (!notes?.length) return text
    const before = (h: number) => (part === null ? parts.slice(0, h).reduce((k, p) => k + count(p), 0) : 0)
    return <Marked text={text} notes={notes.map((n) => ({ ...n, w: n.w + before(n.h), of: n }))} first={explanation!.words[0]} open={open?.note ?? null} onOpen={setOpen} />
  }
  return { words, card: open && <Card {...open} onClose={close} /> }
}

const count = (s: string) => s.split(/\s+/).filter(Boolean).length

/** The verse exactly as it is written; a word with a note is only given a faint line of dots. */
function Marked({ text, notes, first, open, onOpen }: { text: string; notes: (WordNote & { of: WordNote })[]; first: WordNote; open: WordNote | null; onOpen: (o: Open | null) => void }) {
  const bits = text.split(/(\s+)/)
  const out = []
  let word = 0
  for (let i = 0; i < bits.length; i++) {
    if (!bits[i].trim()) {
      out.push(<Fragment key={i}>{bits[i]}</Fragment>)
      continue
    }
    const note = notes.find((n) => n.w === word)
    if (!note) {
      out.push(<Fragment key={i}>{bits[i]}</Fragment>)
      word++
      continue
    }
    const key = i
    let phrase = bits[i]
    for (let k = 1; k < note.n; k++) phrase += bits[++i] + bits[++i]
    word += note.n
    const press = (e: MouseEvent<HTMLElement> | KeyboardEvent<HTMLElement>) => {
      // the verse under the word keeps its own press: this one is for the meaning
      e.stopPropagation()
      e.preventDefault()
      onOpen(open === note.of ? null : { note: note.of, at: e.currentTarget })
      // after a click the space bar goes back to playing the poem
      if (e.type === 'click' && e.detail) e.currentTarget.blur()
    }
    // one stop for the Tab key in the whole poem; the arrows go from word to word
    const move = (e: KeyboardEvent<HTMLElement>) => {
      const all = [...document.querySelectorAll<HTMLElement>('.gloss')].filter((x) => x.offsetParent)
      const next = all[all.indexOf(e.currentTarget) + (e.key === 'ArrowLeft' ? 1 : -1)]
      e.stopPropagation()
      e.preventDefault()
      if (next) {
        onOpen(null)
        next.focus()
      }
    }
    out.push(
      <span
        key={key}
        role="button"
        tabIndex={note.of === first ? 0 : -1}
        aria-expanded={open === note.of}
        aria-describedby={open === note.of ? 'gloss-card' : undefined}
        className="gloss"
        onClick={press}
        onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ' ? press(e) : (e.key === 'ArrowLeft' || e.key === 'ArrowRight') && move(e))}
      >
        {phrase}
      </span>,
    )
  }
  return <>{out}</>
}

/** A small card by the word: what it means, in the commentator's words, and whose words they are. */
function Card({ note, at, onClose }: Open & { onClose: () => void }) {
  const card = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = card.current
    if (!el) return
    const word = at.getBoundingClientRect()
    const { offsetWidth: w, offsetHeight: h } = el
    const x = Math.min(Math.max(12, word.left + word.width / 2 - w / 2), document.documentElement.clientWidth - w - 12)
    // above the word when there is room, so the finger does not cover it; otherwise under it
    const y = word.top - h - 6 > 8 ? word.top - h - 6 : word.bottom + 6
    el.style.left = `${x}px`
    el.style.top = `${y}px`
  }, [at, note])
  useEffect(() => {
    const away = (e: Event) => !card.current?.contains(e.target as Node) && !at.contains(e.target as Node) && onClose()
    const key = (e: globalThis.KeyboardEvent) => e.key === 'Escape' && onClose()
    document.addEventListener('pointerdown', away)
    window.addEventListener('scroll', onClose, { capture: true, passive: true })
    window.addEventListener('resize', onClose)
    window.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('pointerdown', away)
      window.removeEventListener('scroll', onClose, { capture: true })
      window.removeEventListener('resize', onClose)
      window.removeEventListener('keydown', key)
    }
  }, [at, onClose])
  return createPortal(
    <div
      ref={card}
      id="gloss-card"
      role="tooltip"
      className="fixed top-0 left-0 z-[45] w-max max-w-[min(20rem,calc(100vw-1.5rem))] rounded-xl border border-gold/40 bg-ink-3 px-4 py-2.5 shadow-[0_14px_40px_-12px_rgb(0_0_0/0.9)]"
    >
      <p className="font-poem text-lg leading-8 text-paper">
        <span className="text-gold">{note.head}</span>: {note.text}
      </p>
      <p className="mt-0.5 text-xs text-muted">من {note.source}</p>
    </div>,
    document.body,
  )
}

/** One quiet line; pressed, it tells when and why the poem was said. */
export function Occasion({ explanation, className = '' }: { explanation: Explanation | null; className?: string }) {
  const [open, setOpen] = useState(false)
  useEffect(() => setOpen(false), [explanation])
  const occasion = explanation?.occasion
  if (!occasion) return null
  return (
    <div className={className}>
      <button
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="mx-auto flex h-11 items-center gap-1 whitespace-nowrap rounded-full px-4 text-sm text-paper-dim transition hover:text-gold active:text-gold lg:h-9"
      >
        مناسبة القصيدة <ChevronDown size={15} className={`transition ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div className="mx-auto max-w-prose pb-2 text-center">
          <p className="font-poem text-lg leading-9 text-paper">{occasion.text}</p>
          <p className="mt-1 text-xs text-muted">من {occasion.source}</p>
        </div>
      )}
    </div>
  )
}
