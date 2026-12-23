import { AmbienceSound, Particles, scheduleAmbience, type Ambience } from '../ambience'
import type { Verse } from '../api'

/**
 * The gift clip, made entirely in the browser: the painting drawn on a canvas with a slow drift, the
 * verse being recited written over it, rain or embers on top, and the voice mixed with the ambience.
 * Where the browser can encode video itself (WebCodecs), frames are encoded as fast as they can be
 * drawn, a minute of clip in a few seconds; elsewhere the canvas and the mixed sound are recorded in
 * real time with MediaRecorder. Either way nothing is uploaded.
 */
export type FormatId = 'story' | 'reel' | 'post' | 'youtube' | 'device'

export interface Format {
  id: FormatId
  label: string
  hint: string
  w: number
  h: number
  max: number // seconds the platform accepts
}

export function formats(): Format[] {
  const sw = screen.width * devicePixelRatio
  const sh = screen.height * devicePixelRatio
  const k = 1920 / Math.max(sw, sh)
  const even = (x: number) => Math.round((x * k) / 2) * 2
  return [
    { id: 'reel', label: 'ريلز · تيك توك · شورتس', hint: '٩:١٦ حتى ٣ دقائق', w: 1080, h: 1920, max: 180 },
    { id: 'story', label: 'ستوري', hint: '٩:١٦ حتى دقيقة', w: 1080, h: 1920, max: 60 },
    { id: 'post', label: 'منشور إنستغرام', hint: '٤:٥', w: 1080, h: 1350, max: 180 },
    { id: 'youtube', label: 'يوتيوب', hint: '١٦:٩', w: 1920, h: 1080, max: 600 },
    { id: 'device', label: 'مقاس جهازي', hint: 'للحفظ في الاستديو', w: even(sw), h: even(sh), max: 600 },
  ]
}

export interface Timed {
  verse: Verse
  start: number // second in the audio where this verse begins
}

export interface GiftInput {
  format: Format
  image: string | null // same-origin URL, so the canvas stays exportable; null: the poem alone
  audio: Blob | null // null: no recitation, only the ambience
  length?: number // seconds the verses (or the painting) stay when there is no recitation
  timeline: Timed[]
  title: string
  poet: string
  to: string
  from: string
  message: string
  painting: string // "The Starry Night · Van Gogh"
  fx: Ambience[]
  canvas?: HTMLCanvasElement // shown to the user as a live preview while it records
}

export interface GiftVideo {
  blob: Blob
  ext: 'mp4' | 'webm'
  seconds: number
}

const INTRO = 3.2
const OUTRO = 3
const HOLD = 9 // how long the painting alone stays on screen

function pickMime() {
  const options = ['video/mp4;codecs=avc1.42E01E,mp4a.40.2', 'video/mp4', 'video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm']
  return options.find((m) => MediaRecorder.isTypeSupported(m)) ?? ''
}

export function canMakeVideo() {
  return typeof MediaRecorder !== 'undefined' && !!HTMLCanvasElement.prototype.captureStream && !!pickMime()
}

const FPS = 30

/** The container the fast path can write here: MP4 (H.264 + AAC) where the browser encodes both;
 * WebM only where real-time recording would give WebM anyway, so going fast never costs MP4. */
async function fastKind(w: number, h: number): Promise<'mp4' | 'webm' | null> {
  if (typeof VideoEncoder === 'undefined' || typeof AudioEncoder === 'undefined' || typeof OfflineAudioContext === 'undefined') return null
  try {
    const { canEncode } = await import('./encode')
    if (await canEncode('mp4', w, h)) return 'mp4'
    const recorder = typeof MediaRecorder !== 'undefined' ? pickMime() : ''
    if (!recorder.startsWith('video/mp4') && (await canEncode('webm', w, h))) return 'webm'
  } catch {
    /* no fast path: record in real time */
  }
  return null
}

/** Load the encoder ahead of time (the gift panel opens long before the button is pressed). */
export function prepareVideo() {
  if (typeof VideoEncoder !== 'undefined') void import('./encode').catch(() => {})
}

async function encodeFast(
  kind: 'mp4' | 'webm',
  canvas: HTMLCanvasElement,
  total: number,
  draw: (t: number, step: number) => void,
  mix: (ac: OfflineAudioContext) => void,
  onProgress: (p: number) => void,
  signal: AbortSignal,
): Promise<GiftVideo> {
  const { encode } = await import('./encode')
  const sr = 48000
  const oac = new OfflineAudioContext({ numberOfChannels: 2, length: Math.ceil(sr * total), sampleRate: sr })
  mix(oac)
  const sound = await oac.startRendering()
  // particles move as far per video frame as they would in two screen frames
  const blob = await encode(kind, canvas, sound, total, FPS, (t) => draw(t, 60 / FPS), onProgress, signal)
  return { blob, ext: kind, seconds: total }
}

function loadImage(src: string) {
  return new Promise<HTMLImageElement>((ok, fail) => {
    const img = new Image()
    img.onload = () => ok(img)
    img.onerror = () => fail(new Error('تعذَّر تحميل صورة اللوحة'))
    img.src = src
  })
}

/** Break Arabic text into lines that fit the width (canvas does not wrap). */
function wrap(ctx: CanvasRenderingContext2D, text: string, width: number) {
  const words = text.split(/\s+/).filter(Boolean)
  const lines: string[] = []
  let line = ''
  for (const w of words) {
    const next = line ? `${line} ${w}` : w
    if (line && ctx.measureText(next).width > width) {
      lines.push(line)
      line = w
    } else line = next
  }
  if (line) lines.push(line)
  return lines
}

const ease = (x: number) => (x <= 0 ? 0 : x >= 1 ? 1 : x * x * (3 - 2 * x))

export async function renderGift(input: GiftInput, onProgress: (p: number) => void, signal: AbortSignal): Promise<GiftVideo> {
  const { format: f } = input
  const W = f.w
  const H = f.h
  const portrait = H > W
  const u = Math.min(W, H) / 1080 // one "unit" scales type and margins to the format

  const canvas = input.canvas ?? document.createElement('canvas')
  canvas.width = W
  canvas.height = H
  const ctx = canvas.getContext('2d')!

  const [img] = await Promise.all([input.image ? loadImage(input.image) : Promise.resolve(null), document.fonts.load(`${Math.round(60 * u)}px Amiri`), document.fonts.load(`${Math.round(30 * u)}px "IBM Plex Sans Arabic"`)])

  // -- sound: voice + ambience into one recording node (nothing plays on the speakers) --------
  const ac = new AudioContext()
  const dest = ac.createMediaStreamDestination()
  const voice = input.audio ? await ac.decodeAudioData(await input.audio.arrayBuffer()) : null
  const voiceLen = Math.min(voice ? voice.duration : input.length ?? HOLD, f.max - INTRO - OUTRO)
  const hasVerses = input.timeline.length > 0
  const total = INTRO + voiceLen + OUTRO
  const ambience = new AmbienceSound(ac, dest)

  // -- drawing ---------------------------------------------------------------------------------
  const particles = new Particles()
  const fx = new Set(input.fx)
  const drift = (t: number) => 1.04 + 0.08 * (t / total)

  const drawBackdrop = (t: number) => {
    const g = ctx.createLinearGradient(0, 0, 0, H)
    g.addColorStop(0, '#1d1812')
    g.addColorStop(1, '#0c0a08')
    ctx.fillStyle = g
    ctx.fillRect(0, 0, W, H)
    const glow = ctx.createRadialGradient(W / 2, H * (0.42 + 0.03 * Math.sin(t / 5)), 0, W / 2, H / 2, Math.max(W, H) * 0.6)
    glow.addColorStop(0, 'rgba(214, 178, 110, 0.16)')
    glow.addColorStop(1, 'rgba(214, 178, 110, 0)')
    ctx.fillStyle = glow
    ctx.fillRect(0, 0, W, H)
    // a thin gold frame, like the border of an old manuscript page
    ctx.strokeStyle = 'rgba(214, 178, 110, 0.35)'
    ctx.lineWidth = 2 * u
    ctx.strokeRect(40 * u, 40 * u, W - 80 * u, H - 80 * u)
    ctx.strokeRect(52 * u, 52 * u, W - 104 * u, H - 104 * u)
  }

  // what never moves (the blurred backdrop and the painting's shadow) is drawn once and reused:
  // a 28 px blur and a 50 px shadow over the whole frame were most of each frame's cost
  let still: HTMLCanvasElement | null = null
  const box = !hasVerses
    ? { x: 70 * u, y: 170 * u, w: W - 140 * u, h: H - 400 * u }
    : portrait
      ? { x: 70 * u, y: 150 * u, w: W - 140 * u, h: H * 0.5 }
      : { x: W * 0.47, y: 70 * u, w: W * 0.5, h: H - 140 * u }

  const drawPainting = (t: number) => {
    if (!img) return drawBackdrop(t)
    const fit = Math.min(box.w / img.width, box.h / img.height)
    const pw = img.width * fit
    const ph = img.height * fit
    const px = box.x + (box.w - pw) / 2
    const py = box.y + (box.h - ph) / 2
    if (!still) {
      still = document.createElement('canvas')
      still.width = W
      still.height = H
      const s = still.getContext('2d')!
      // a blurred, darkened copy fills the frame; the painting itself sits whole on top of it
      const cover = Math.max(W / img.width, H / img.height) * 1.1
      s.save()
      s.filter = 'blur(28px) brightness(0.45)'
      s.drawImage(img, (W - img.width * cover) / 2, (H - img.height * cover) / 2, img.width * cover, img.height * cover)
      s.restore()
      s.fillStyle = 'rgba(10, 8, 6, 0.35)'
      s.fillRect(0, 0, W, H)
      s.save()
      s.shadowColor = 'rgba(0,0,0,0.6)'
      s.shadowBlur = 50 * u
      s.fillStyle = '#000'
      s.fillRect(px, py, pw, ph)
      s.restore()
    }
    ctx.drawImage(still, 0, 0)
    ctx.save()
    ctx.beginPath()
    ctx.rect(px, py, pw, ph)
    ctx.clip()
    const z = drift(t)
    const pan = Math.sin(t / 9) * 0.015
    ctx.drawImage(img, px - (pw * (z - 1)) / 2 + pw * pan, py - (ph * (z - 1)) / 2, pw * z, ph * z)
    ctx.restore()
    ctx.strokeStyle = 'rgba(214, 178, 110, 0.55)'
    ctx.lineWidth = 2 * u
    ctx.strokeRect(px - 8 * u, py - 8 * u, pw + 16 * u, ph + 16 * u)
    return { px, py, pw, ph }
  }

  const text = (s: string, x: number, y: number, size: number, color: string, font = 'Amiri', weight = '400') => {
    ctx.font = `${weight} ${Math.round(size)}px ${font === 'Amiri' ? 'Amiri, serif' : '"IBM Plex Sans Arabic", sans-serif'}`
    ctx.fillStyle = color
    ctx.fillText(s, x, y)
  }

  // the text column: under the painting in portrait, beside it in landscape
  const col = !img || !hasVerses
    ? { x: W / 2, w: W - 220 * u, top: 220 * u }
    : portrait
      ? { x: W / 2, w: W - 140 * u, top: 150 * u + H * 0.5 + 60 * u }
      : { x: W * 0.235, w: W * 0.4, top: 0 }

  const drawVerse = (verse: Verse, alpha: number) => {
    ctx.save()
    ctx.globalAlpha = alpha
    ctx.textAlign = 'center'
    ctx.direction = 'rtl'
    const size = (portrait ? 68 : 56) * u
    ctx.font = `400 ${Math.round(size)}px Amiri, serif`
    const lines = verse.flatMap((h) => wrap(ctx, h, col.w))
    const lh = size * 1.75
    const block = lines.length * lh
    const cy = !img ? H / 2 : portrait ? col.top + (H - 170 * u - col.top) / 2 : H / 2
    ctx.shadowColor = 'rgba(0,0,0,0.8)'
    ctx.shadowBlur = 18 * u
    lines.forEach((l, i) => text(l, col.x, cy - block / 2 + lh * (i + 0.72), size, '#f3ead8'))
    ctx.restore()
  }

  const drawFrame = (t: number, step = 1) => {
    ctx.clearRect(0, 0, W, H)
    drawPainting(t)
    ctx.textAlign = 'center'
    ctx.direction = 'rtl'

    // header: poem and poet
    const head = portrait || !img ? 110 * u : 120 * u
    if (input.title) text(input.title, col.x, head, 40 * u, '#d6b26e')
    if (input.poet) text(input.poet, col.x, head + 46 * u, 26 * u, 'rgba(243,234,216,0.7)', 'sans')

    // the verse heard now
    const v = t - INTRO
    if (hasVerses && v >= 0 && v < voiceLen) {
      let i = 0
      while (i + 1 < input.timeline.length && v >= input.timeline[i + 1].start) i++
      const start = input.timeline[i]?.start ?? 0
      const end = input.timeline[i + 1]?.start ?? voiceLen
      const last = i + 1 === input.timeline.length
      const a = ease((v - start) / 0.6) * (last ? 1 : ease((end - v) / 0.4))
      if (input.timeline[i]) drawVerse(input.timeline[i].verse, a)
    }

    // footer: the painting's name and the site
    ctx.save()
    ctx.globalAlpha = 0.65
    const foot = H - 60 * u
    if (input.painting) text(input.painting, col.x, foot - 34 * u, (hasVerses ? 22 : 28) * u, '#f3ead8', 'sans')
    text('مُعلَّقة', col.x, foot, 22 * u, '#d6b26e', 'sans', '500')
    ctx.restore()

    particles.draw(ctx, W, H, fx, 1.6 * u, step)

    // the dedication opens the clip, the signature closes it
    const card = (alpha: number, lines: { s: string; size: number; color: string; font?: string }[]) => {
      if (alpha <= 0) return
      ctx.save()
      ctx.globalAlpha = alpha
      ctx.fillStyle = 'rgba(12, 10, 8, 0.82)'
      ctx.fillRect(0, 0, W, H)
      ctx.textAlign = 'center'
      ctx.direction = 'rtl'
      const all: { s: string; size: number; color: string; font?: string }[] = []
      for (const l of lines) {
        ctx.font = `${Math.round(l.size)}px Amiri, serif`
        for (const w of wrap(ctx, l.s, W * 0.78)) all.push({ ...l, s: w })
      }
      const h = all.reduce((n, l) => n + l.size * 1.7, 0)
      let y = H / 2 - h / 2
      for (const l of all) {
        y += l.size * 1.7
        text(l.s, W / 2, y - l.size * 0.5, l.size, l.color, l.font)
      }
      ctx.restore()
    }
    const intro = [
      ...(input.to ? [{ s: `إلى ${input.to}`, size: 70 * u, color: '#d6b26e' }] : [{ s: 'إهداء', size: 70 * u, color: '#d6b26e' }]),
      ...(input.message ? [{ s: input.message, size: 44 * u, color: '#f3ead8' }] : []),
      ...(input.title ? [{ s: `${input.title}${input.poet ? ' · ' + input.poet : ''}`, size: 30 * u, color: 'rgba(243,234,216,0.65)', font: 'sans' }] : []),
    ]
    card(t < INTRO - 0.8 ? 1 : 1 - ease((t - (INTRO - 0.8)) / 0.8), intro)
    const outro = [
      { s: input.from ? `مع المودة، ${input.from}` : 'مع المودة', size: 56 * u, color: '#d6b26e' },
      { s: 'مُعلَّقة', size: 28 * u, color: 'rgba(243,234,216,0.6)', font: 'sans' },
    ]
    card(ease((t - (total - OUTRO)) / 0.8), outro)
  }

  // -- fast: encode frame by frame, the sound mixed offline ---------------------------------------
  const fast = await fastKind(W, H)
  if (fast) {
    try {
      const out = await encodeFast(fast, canvas, total, drawFrame, (oac) => {
        for (const k of fx) scheduleAmbience(oac, oac.destination, k, k === 'rain' ? 0.25 : 0.3, total - 1.2)
        if (voice) {
          const src = oac.createBufferSource()
          src.buffer = voice
          const gain = oac.createGain()
          src.connect(gain).connect(oac.destination)
          src.start(INTRO, 0, voiceLen)
          gain.gain.setValueAtTime(1, INTRO + voiceLen - 0.6)
          gain.gain.linearRampToValueAtTime(0, INTRO + voiceLen)
        }
      }, onProgress, signal)
      void ac.close()
      return out
    } catch (e) {
      if (signal.aborted) {
        void ac.close()
        throw new DOMException('aborted', 'AbortError')
      }
      console.warn('fast video encoding failed, recording in real time instead', e)
      onProgress(0)
    }
  }

  // -- record in real time ---------------------------------------------------------------------
  const mime = pickMime()
  const stream = new MediaStream([...canvas.captureStream(30).getVideoTracks(), ...dest.stream.getAudioTracks()])
  const rec = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 4_000_000, audioBitsPerSecond: 160_000 })
  const chunks: Blob[] = []
  rec.ondataavailable = (e) => e.data.size && chunks.push(e.data)
  const done = new Promise<void>((ok) => (rec.onstop = () => ok()))

  drawFrame(0)
  if (ac.state === 'suspended') await ac.resume()
  rec.start(1000)
  const t0 = ac.currentTime
  for (const k of fx) ambience.start(k, k === 'rain' ? 0.25 : 0.3)
  const src = ac.createBufferSource()
  if (voice) {
    src.buffer = voice
    const gain = ac.createGain()
    src.connect(gain).connect(dest)
    src.start(t0 + INTRO, 0, voiceLen)
    gain.gain.setValueAtTime(1, t0 + INTRO + voiceLen - 0.6)
    gain.gain.linearRampToValueAtTime(0, t0 + INTRO + voiceLen)
  }

  // the audio clock leads; frames follow it, so a slow frame never puts the words out of step
  await new Promise<void>((ok) => {
    let stopping = false
    const tick = () => {
      const t = ac.currentTime - t0
      drawFrame(Math.min(t, total))
      onProgress(Math.min(1, t / total))
      if (!stopping && t >= total - 1.2) {
        stopping = true
        ambience.stopAll()
      }
      if (t >= total || signal.aborted) return ok()
      // requestAnimationFrame stops in a hidden tab; a timer keeps the clip going (more slowly)
      if (document.hidden) setTimeout(tick, 33)
      else requestAnimationFrame(tick)
    }
    tick()
  })

  rec.stop()
  await done
  src.disconnect()
  void ac.close()
  stream.getTracks().forEach((t) => t.stop())
  if (signal.aborted) throw new DOMException('aborted', 'AbortError')
  return { blob: new Blob(chunks, { type: mime.split(';')[0] }), ext: mime.startsWith('video/mp4') ? 'mp4' : 'webm', seconds: total }
}
