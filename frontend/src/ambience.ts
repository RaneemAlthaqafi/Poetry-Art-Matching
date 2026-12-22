/**
 * Ambient rain and fire for the immersive view, synthesised with the Web Audio API: no audio files,
 * no licences, nothing to download. Rain is band-passed noise plus random drops; fire is a low
 * rumble plus random crackles.
 */
export type Ambience = 'rain' | 'fire'

function noiseBuffer(ctx: BaseAudioContext, seconds = 3, brown = false) {
  const buf = ctx.createBuffer(1, ctx.sampleRate * seconds, ctx.sampleRate)
  const d = buf.getChannelData(0)
  let last = 0
  for (let i = 0; i < d.length; i++) {
    const w = Math.random() * 2 - 1
    if (brown) {
      last = (last + 0.02 * w) / 1.02
      d[i] = last * 3.5
    } else d[i] = w
  }
  return buf
}

export class AmbienceSound {
  private ctx: AudioContext | null = null
  private nodes = new Map<Ambience, { gain: GainNode; stop: () => void }>()
  private out: AudioNode | null = null

  /** By default it plays to the speakers; the gift video passes its own context and recording node. */
  constructor(ctx?: AudioContext, out?: AudioNode) {
    this.ctx = ctx ?? null
    this.out = out ?? null
  }

  private context() {
    if (!this.ctx) this.ctx = new AudioContext()
    if (this.ctx.state === 'suspended') void this.ctx.resume()
    return this.ctx
  }

  start(kind: Ambience, volume = 0.5) {
    if (this.nodes.has(kind)) return
    const ctx = this.context()
    const out = ctx.createGain()
    out.gain.setValueAtTime(0, ctx.currentTime)
    out.gain.linearRampToValueAtTime(volume, ctx.currentTime + 1.5)
    out.connect(this.out ?? ctx.destination)

    const bed = ctx.createBufferSource()
    bed.buffer = noiseBuffer(ctx, 4, kind === 'fire')
    bed.loop = true
    const filter = ctx.createBiquadFilter()
    if (kind === 'rain') {
      filter.type = 'bandpass'
      filter.frequency.value = 2400
      filter.Q.value = 0.6
    } else {
      filter.type = 'lowpass'
      filter.frequency.value = 500
    }
    const bedGain = ctx.createGain()
    bedGain.gain.value = kind === 'rain' ? 0.35 : 0.9
    bed.connect(filter).connect(bedGain).connect(out)
    bed.start()

    // drops (rain) or crackles (fire): short filtered noise bursts at random moments
    const burst = noiseBuffer(ctx, 0.05)
    let timer = 0
    const tick = () => {
      const n = kind === 'rain' ? 3 : 1
      for (let i = 0; i < n; i++) {
        const src = ctx.createBufferSource()
        src.buffer = burst
        const f = ctx.createBiquadFilter()
        f.type = kind === 'rain' ? 'highpass' : 'bandpass'
        f.frequency.value = kind === 'rain' ? 3000 + Math.random() * 3000 : 1200 + Math.random() * 2500
        const g = ctx.createGain()
        const t = ctx.currentTime + Math.random() * 0.1
        const peak = kind === 'rain' ? 0.05 + Math.random() * 0.08 : 0.15 + Math.random() * 0.45
        g.gain.setValueAtTime(peak, t)
        g.gain.exponentialRampToValueAtTime(0.001, t + (kind === 'rain' ? 0.03 : 0.04 + Math.random() * 0.06))
        src.connect(f).connect(g).connect(out)
        src.start(t)
      }
      timer = window.setTimeout(tick, kind === 'rain' ? 30 + Math.random() * 60 : 80 + Math.random() * 400)
    }
    tick()

    this.nodes.set(kind, {
      gain: out,
      stop: () => {
        window.clearTimeout(timer)
        out.gain.cancelScheduledValues(ctx.currentTime)
        out.gain.setValueAtTime(out.gain.value, ctx.currentTime)
        out.gain.linearRampToValueAtTime(0, ctx.currentTime + 0.8)
        window.setTimeout(() => {
          bed.stop()
          out.disconnect()
        }, 900)
      },
    })
  }

  setVolume(kind: Ambience, volume: number) {
    const n = this.nodes.get(kind)
    if (!n || !this.ctx) return
    const t = this.ctx.currentTime
    n.gain.gain.cancelScheduledValues(t)
    n.gain.gain.setValueAtTime(n.gain.gain.value, t)
    n.gain.gain.linearRampToValueAtTime(volume, t + 0.15)
  }

  stop(kind: Ambience) {
    this.nodes.get(kind)?.stop()
    this.nodes.delete(kind)
  }

  stopAll() {
    for (const k of [...this.nodes.keys()]) this.stop(k)
  }

  /** Stop at once and release the audio device: nothing can keep playing after this. */
  dispose() {
    this.nodes.clear()
    const ctx = this.ctx
    this.ctx = null
    if (ctx && ctx.state !== 'closed') void ctx.close()
  }
}

/**
 * The same rain and fire, written ahead of time into an offline context (the gift video made faster
 * than real time): the drops and crackles are summed into one buffer instead of being timed live.
 */
export function scheduleAmbience(ctx: BaseAudioContext, dest: AudioNode, kind: Ambience, volume: number, until: number) {
  const out = ctx.createGain()
  out.gain.setValueAtTime(0, 0)
  out.gain.linearRampToValueAtTime(volume, 1.5)
  out.gain.setValueAtTime(volume, until)
  out.gain.linearRampToValueAtTime(0, until + 0.8)
  out.connect(dest)

  const bed = ctx.createBufferSource()
  bed.buffer = noiseBuffer(ctx, 4, kind === 'fire')
  bed.loop = true
  const filter = ctx.createBiquadFilter()
  if (kind === 'rain') {
    filter.type = 'bandpass'
    filter.frequency.value = 2400
    filter.Q.value = 0.6
  } else {
    filter.type = 'lowpass'
    filter.frequency.value = 500
  }
  const bedGain = ctx.createGain()
  bedGain.gain.value = kind === 'rain' ? 0.35 : 0.9
  bed.connect(filter).connect(bedGain).connect(out)
  bed.start(0)
  bed.stop(until + 1)

  // a 12-second loop of drops or crackles: noise bursts with the live version's timing and decay
  const sr = ctx.sampleRate
  const loop = ctx.createBuffer(1, sr * 12, sr)
  const d = loop.getChannelData(0)
  const burstLen = Math.round(sr * 0.05)
  for (let t = 0; t < 12; t += kind === 'rain' ? 0.03 + Math.random() * 0.06 : 0.08 + Math.random() * 0.4) {
    for (let n = 0; n < (kind === 'rain' ? 3 : 1); n++) {
      const at = Math.round((t + Math.random() * 0.1) * sr)
      const peak = kind === 'rain' ? 0.05 + Math.random() * 0.08 : 0.15 + Math.random() * 0.45
      const decay = (kind === 'rain' ? 0.03 : 0.04 + Math.random() * 0.06) * sr
      const k = Math.log(0.001 / peak) / decay
      for (let i = 0; i < burstLen && at + i < d.length; i++) d[at + i] += (Math.random() * 2 - 1) * peak * Math.exp(k * Math.min(i, decay))
    }
  }
  const drops = ctx.createBufferSource()
  drops.buffer = loop
  drops.loop = true
  const f = ctx.createBiquadFilter()
  f.type = kind === 'rain' ? 'highpass' : 'bandpass'
  f.frequency.value = kind === 'rain' ? 4500 : 2400
  drops.connect(f).connect(out)
  drops.start(0)
  drops.stop(until + 1)
}

/** Rain streaks and rising embers; `draw` paints one frame on any 2D context (screen or gift video).
 * `step` moves them as far as that many screen frames would (a 30 fps video frame is two of them). */
export class Particles {
  private rain: P[] = []
  private embers: P[] = []

  draw(ctx: CanvasRenderingContext2D, w: number, h: number, active: Set<Ambience>, scale: number, step = 1) {
    const { rain, embers } = this
    const m = scale * step // how far things move this frame; `scale` alone sizes them
    if (active.has('rain')) {
      while (rain.length < 260) rain.push({ x: Math.random() * w, y: Math.random() * -h, v: 14 + Math.random() * 10, l: 14 + Math.random() * 18, life: 0, size: 1 })
    }
    ctx.save()
    ctx.strokeStyle = 'rgba(200, 215, 235, 0.35)'
    ctx.lineWidth = 1 * scale
    ctx.beginPath()
    for (let i = rain.length - 1; i >= 0; i--) {
      const p = rain[i]
      p.y += p.v * m
      p.x -= 1.5 * m
      ctx.moveTo(p.x, p.y)
      ctx.lineTo(p.x + 2 * scale, p.y - p.l * scale)
      if (p.y > h) {
        if (active.has('rain')) {
          p.y = Math.random() * -60
          p.x = Math.random() * w * 1.1
        } else rain.splice(i, 1)
      }
    }
    ctx.stroke()

    if (active.has('fire')) {
      const g = ctx.createLinearGradient(0, h, 0, h * 0.55)
      g.addColorStop(0, 'rgba(255, 120, 40, 0.22)')
      g.addColorStop(1, 'rgba(255, 120, 40, 0)')
      ctx.fillStyle = g
      ctx.fillRect(0, h * 0.55, w, h * 0.45)
      for (let k = 0; k < step; k++) if (embers.length < 90 && Math.random() < 0.6)
        embers.push({ x: Math.random() * w, y: h + 10, v: 0.8 + Math.random() * 1.6, l: 0, life: 1, size: 1 + Math.random() * 2.2 })
    }
    for (let i = embers.length - 1; i >= 0; i--) {
      const p = embers[i]
      p.y -= p.v * m
      p.x += Math.sin(p.y / 40) * 0.6 * m
      p.life -= 0.004 * step
      ctx.fillStyle = `rgba(255, ${150 + Math.floor(Math.random() * 60)}, 60, ${Math.max(0, p.life)})`
      ctx.beginPath()
      ctx.arc(p.x, p.y, p.size * scale, 0, Math.PI * 2)
      ctx.fill()
      if (p.life <= 0 || p.y < h * 0.15) embers.splice(i, 1)
    }
    ctx.restore()
  }
}
type P = { x: number; y: number; v: number; l: number; life: number; size: number }

/** Rain and embers over the painting in the immersive view. */
export function runParticles(canvas: HTMLCanvasElement, kinds: () => Set<Ambience>) {
  const ctx = canvas.getContext('2d')!
  let w = 0
  let h = 0
  const resize = () => {
    w = canvas.width = canvas.clientWidth * devicePixelRatio
    h = canvas.height = canvas.clientHeight * devicePixelRatio
  }
  resize()
  window.addEventListener('resize', resize)
  const field = new Particles()
  let raf = 0
  const frame = () => {
    ctx.clearRect(0, 0, w, h)
    field.draw(ctx, w, h, kinds(), devicePixelRatio)
    raf = requestAnimationFrame(frame)
  }
  raf = requestAnimationFrame(frame)
  return () => {
    cancelAnimationFrame(raf)
    window.removeEventListener('resize', resize)
  }
}
