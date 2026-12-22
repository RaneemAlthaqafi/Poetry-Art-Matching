/**
 * The fast path of the gift video: WebCodecs encoders and an MP4/WebM writer (mediabunny), loaded only
 * when a video is about to be made. Named imports, so only the writing half of the library is bundled.
 */
import { AudioBufferSource, BufferTarget, CanvasSource, canEncodeAudio, canEncodeVideo, Mp4OutputFormat, Output, WebMOutputFormat } from 'mediabunny'

const AUDIO = { numberOfChannels: 2, sampleRate: 48000, bitrate: 160_000 }
const VIDEO_BITRATE = 4_000_000

export async function canEncode(kind: 'mp4' | 'webm', width: number, height: number) {
  return kind === 'mp4'
    ? (await canEncodeVideo('avc', { width, height, bitrate: VIDEO_BITRATE })) && (await canEncodeAudio('aac', AUDIO))
    : (await canEncodeVideo('vp9', { width, height, bitrate: VIDEO_BITRATE })) && (await canEncodeAudio('opus', AUDIO))
}

// a message-channel task lets the page repaint (progress, preview) without the 1 s timer clamp of hidden tabs
const yieldToPage = () =>
  new Promise<void>((ok) => {
    const ch = new MessageChannel()
    ch.port1.onmessage = () => ok()
    ch.port2.postMessage(0)
  })

/** Draw each frame on the canvas and encode it, as fast as the device allows; the sound is already mixed. */
export async function encode(
  kind: 'mp4' | 'webm',
  canvas: HTMLCanvasElement,
  sound: AudioBuffer,
  seconds: number,
  fps: number,
  draw: (t: number) => void,
  onProgress: (p: number) => void,
  signal: AbortSignal,
): Promise<Blob> {
  const target = new BufferTarget()
  const output = new Output({ format: kind === 'mp4' ? new Mp4OutputFormat({ fastStart: 'in-memory' }) : new WebMOutputFormat(), target })
  const video = new CanvasSource(canvas, { codec: kind === 'mp4' ? 'avc' : 'vp9', bitrate: VIDEO_BITRATE, keyFrameInterval: 2 })
  const audio = new AudioBufferSource({ codec: kind === 'mp4' ? 'aac' : 'opus', bitrate: AUDIO.bitrate })
  output.addVideoTrack(video, { frameRate: fps })
  output.addAudioTrack(audio)
  await output.start()
  try {
    await audio.add(sound)
    audio.close()
    const frames = Math.ceil(seconds * fps)
    for (let i = 0; i < frames; i++) {
      if (signal.aborted) throw new DOMException('aborted', 'AbortError')
      draw(i / fps)
      await video.add(i / fps, 1 / fps)
      onProgress((i + 1) / frames)
      if (i % 3 === 0) await yieldToPage()
    }
    video.close()
    await output.finalize()
  } catch (e) {
    await output.cancel().catch(() => {})
    throw e
  }
  return new Blob([target.buffer!], { type: kind === 'mp4' ? 'video/mp4' : 'video/webm' })
}
