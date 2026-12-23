import { Loader2, Search, X } from 'lucide-react'
import { useEffect, useId, useRef, type KeyboardEvent, type ReactNode } from 'react'
import { judge, PLATFORMS, platformOf, readHandle, type Platform, type Recipient } from '../gift/recipient'

const HINT = {
  name: 'الاسم الأول وحده، حفظاً لخصوصية من تهديه.',
  handle: 'المعرِّف يكتبه الزائر، ولا نتحقق من صاحب الحساب.',
}

/**
 * To whom: by first name, or by a handle on a chosen network. The same control writes a public
 * dedication's recipient and searches the dedications, so the sender and the one who looks for
 * their own type the same thing.
 */
export function RecipientField({
  value,
  onChange,
  variant = 'form',
  label,
  busy = false,
}: {
  value: Recipient
  onChange: (r: Recipient) => void
  /** form: the recipient of a dedication being written. search: the box of the dedications page. */
  variant?: 'form' | 'search'
  label?: string
  busy?: boolean
}) {
  const id = useId()
  const search = variant === 'search'
  const byHandle = value.kind === 'handle'
  const verdict = judge(value, search)
  const typed = byHandle ? value.handle : value.name.trim()
  const error = verdict.ok ? undefined : verdict.error
  const todo = !verdict.ok && typed ? verdict.todo : undefined
  const note = error ?? todo ?? (byHandle ? HINT.handle : search ? undefined : HINT.name)
  const what = byHandle ? 'معرِّف' : 'اسم'
  // an @ or a profile link typed where a name is expected is a handle: go there, and keep the cursor in the box
  const box = useRef<HTMLInputElement>(null)
  const refocus = useRef(false)
  useEffect(() => {
    if (!refocus.current) return
    refocus.current = false
    box.current?.focus()
  }, [value.kind])
  const typeName = (text: string) => {
    if (!/^\s*(@|https?:\/\/)/i.test(text)) return onChange({ ...value, name: text.slice(0, 40) })
    refocus.current = true
    onChange({ ...value, kind: 'handle', ...readHandle(text, value.platform) })
  }

  return (
    <div>
      <div className="flex items-center justify-between gap-3">
        {label && (
          <span id={`${id}-label`} className="text-xs text-paper-dim">
            {label}
          </span>
        )}
        <Choice
          label={search ? 'طريقة البحث' : 'طريقة تعريف من تهديه'}
          value={value.kind}
          options={[
            ['name', 'بالاسم'],
            ['handle', 'بالمعرِّف'],
          ]}
          onChange={(kind) => onChange({ ...value, kind })}
          className="inline-grid grid-cols-2 gap-0.5 rounded-full border border-line/70 bg-ink p-0.5"
          render={(text, on) => (
            <span className={`flex h-11 items-center justify-center whitespace-nowrap rounded-full px-5 text-sm transition lg:h-9 ${on ? 'bg-ink-3 text-paper' : 'text-muted hover:text-paper-dim'}`}>
              {text}
            </span>
          )}
        />
      </div>

      {byHandle && (
        <Choice
          label="المنصَّة"
          value={value.platform}
          options={PLATFORMS.map((p) => [p.id, p.label] as const)}
          onChange={(platform) => onChange({ ...value, platform })}
          className="mt-2 grid grid-cols-5 gap-1"
          render={(text, on, key) => (
            <span
              className={`flex min-h-12 flex-col items-center justify-center gap-1 rounded-xl border px-0.5 py-1.5 transition ${on ? 'border-gold/70 bg-gold/10 text-paper' : 'border-line text-muted hover:border-line hover:text-paper-dim'}`}
            >
              <PlatformGlyph platform={key} size={17} className={on ? 'text-gold' : ''} />
              <span className="whitespace-nowrap text-[11px] leading-4">{text}</span>
            </span>
          )}
        />
      )}

      <div
        className={`mt-2 flex items-center gap-2 border bg-ink-2 focus-within:border-gold/60 ${error ? 'border-rose/70' : 'border-line'} ${search ? 'h-12 rounded-full px-4' : 'h-11 rounded-xl !bg-ink/60 px-3'}`}
      >
        {search && <Search size={17} className="shrink-0 text-muted" aria-hidden />}
        {/* a handle is Latin: it reads left to right, its @ before it, whatever the page's direction */}
        <div dir={byHandle ? 'ltr' : undefined} className="flex h-full min-w-0 flex-1 items-center gap-1">
          {byHandle && (
            <span aria-hidden className="shrink-0 text-gold/80">
              @
            </span>
          )}
          <input
            key={value.kind}
            ref={box}
            type={search ? 'search' : 'text'}
            value={byHandle ? value.handle : value.name}
            onChange={(e) => (byHandle ? onChange({ ...value, ...readHandle(e.target.value, value.platform) }) : typeName(e.target.value))}
            placeholder={byHandle ? 'اكتب المعرِّف' : search ? 'اكتب اسمك الأول…' : 'الاسم الأول لمن تهديه'}
            aria-label={search ? `ابحث في الإهداءات ب${what} من أُهديت إليه` : `${what} من تهديه`}
            aria-invalid={!!error}
            aria-describedby={note ? `${id}-note` : undefined}
            enterKeyHint={search ? 'search' : undefined}
            autoComplete="off"
            {...(byHandle ? { dir: 'ltr', lang: 'en', autoCapitalize: 'none', autoCorrect: 'off', spellCheck: false } : {})}
            className={`h-full w-full min-w-0 bg-transparent outline-none placeholder:text-muted [&::-webkit-search-cancel-button]:hidden ${search ? 'text-base' : 'text-sm'} ${byHandle ? 'placeholder:text-right' : ''}`}
          />
        </div>
        {busy ? (
          <Loader2 size={16} className="shrink-0 animate-spin text-gold" />
        ) : (
          search &&
          typed && (
            <button
              type="button"
              onClick={() => onChange(byHandle ? { ...value, handle: '' } : { ...value, name: '' })}
              className="-me-2 grid size-11 shrink-0 place-items-center text-muted hover:text-paper"
              aria-label="مسح البحث"
            >
              <X size={16} />
            </button>
          )
        )}
      </div>

      {note && (
        <p id={`${id}-note`} role={error ? 'alert' : undefined} className={`mt-1.5 text-xs leading-5 ${error ? 'text-rose' : todo ? 'text-paper-dim' : 'text-muted'}`}>
          {note}
        </p>
      )}
    </div>
  )
}

/** One of a few, as a radio group: the arrows move the choice, as they do between radio buttons. */
function Choice<T extends string>({
  label,
  value,
  options,
  onChange,
  className,
  render,
}: {
  label: string
  value: T | ''
  options: readonly (readonly [T, string])[]
  onChange: (v: T) => void
  className: string
  render: (text: string, on: boolean, key: T) => ReactNode
}) {
  const at = options.findIndex(([k]) => k === value)
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.key === 'ArrowLeft' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowRight' || e.key === 'ArrowUp' ? -1 : 0
    if (!step) return
    e.preventDefault()
    const next = (Math.max(at, 0) + step + options.length) % options.length
    onChange(options[next][0])
    ;(e.currentTarget.children[next] as HTMLElement | undefined)?.focus()
  }
  return (
    <div role="radiogroup" aria-label={label} onKeyDown={onKey} className={className}>
      {options.map(([k, text], i) => (
        <button
          key={k}
          type="button"
          role="radio"
          aria-checked={k === value}
          tabIndex={i === Math.max(at, 0) ? 0 : -1}
          onClick={() => onChange(k)}
          className="rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-gold/70"
        >
          {render(text, k === value, k)}
        </button>
      ))}
    </div>
  )
}

/** A dedication's recipient as it is read: the name, or the network's mark and the handle. */
export function RecipientName({ to, kind, platform, className = '' }: { to: string; kind?: 'name' | 'handle'; platform?: string | null; className?: string }) {
  if (kind !== 'handle') return <bdi className={className}>{to}</bdi>
  const p = platformOf(platform)
  return (
    <span dir="ltr" className={`inline-flex max-w-full items-center gap-[0.3em] align-baseline font-sans text-[0.78em] [unicode-bidi:isolate] ${className}`}>
      <span className="min-w-0 break-all">@{to}</span>
      {/* last in the handle's own direction, so first for whoever reads the Arabic line: «إلى [X] @name» */}
      {p && <PlatformGlyph platform={p.id} size="1em" className="shrink-0 opacity-80" title={p.label} />}
    </span>
  )
}

/** The networks' marks, drawn here as plain strokes in the page's own line. */
export function PlatformGlyph({ platform, size = 16, className, title }: { platform: Platform; size?: number | string; className?: string; title?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      role={title ? 'img' : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
    >
      {GLYPHS[platform]}
    </svg>
  )
}

const GLYPHS: Record<Platform, ReactNode> = {
  x: <path d="M4 4h4.2L20 20h-4.2zM19.5 4l-6.3 7M10.7 13.1L4.5 20" />,
  instagram: (
    <>
      <rect x="3.5" y="3.5" width="17" height="17" rx="5" />
      <circle cx="12" cy="12" r="4" />
      <path d="M17.2 6.8h.01" />
    </>
  ),
  snapchat: (
    <path d="M12 3.5c-2.8 0-4.6 2-4.6 4.7v2.3l-2 .9 2 1.3c-.6 1.6-1.9 2.7-3.4 3.3 1 .7 2.2 1 3.3 1l.9 1.5c1.3-.4 2.4-.3 3.8.8 1.4-1.1 2.5-1.2 3.8-.8l.9-1.5c1.1 0 2.3-.3 3.3-1-1.5-.6-2.8-1.7-3.4-3.3l2-1.3-2-.9V8.2c0-2.7-1.8-4.7-4.6-4.7z" />
  ),
  tiktok: <path d="M14 3.5v11a4 4 0 1 1-4-4M14 3.5c.3 2.7 2.2 4.5 5 4.8" />,
  telegram: <path d="M20.5 4.5L3.5 11l5.5 2 2 6 3-4 4.5 3.5 2-14zM9 13l7-5" />,
}
