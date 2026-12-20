"""Real-time streaming engine for pre-rendered lo-fi loops."""

from __future__ import annotations

import threading

import numpy as np

from .synth import RenderedTrack, SR

BLOCK = 2048
CROSSFADE_SECONDS = 2.2


class LofiEngine:
    """Streams a loop and cross-fades between generated tracks.

    The audio callback never allocates large objects or touches Qt: it only
    reads two float32 buffers with linear interpolation.
    """

    def __init__(self, sample_rate: int = SR) -> None:
        self.sample_rate = sample_rate
        self._sd = None
        self._stream = None
        self._error: str | None = None

        self._current: RenderedTrack | None = None
        self._pending: RenderedTrack | None = None
        self._next: RenderedTrack | None = None
        self._next_pos = 0.0
        self._pos = 0.0
        self._rate = 1.0
        self._rate_target = 1.0
        self._gain = 0.0
        self._volume = 0.72
        self._playing = False

        self._fade_total = 0
        self._fade_pos = 0
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    @property
    def error(self) -> str | None:
        return self._error

    @property
    def playing(self) -> bool:
        return self._playing

    @property
    def stream_open(self) -> bool:
        return self._stream is not None

    @property
    def track(self) -> RenderedTrack | None:
        return self._current

    @property
    def volume(self) -> float:
        return self._volume

    @property
    def speed(self) -> float:
        return self._rate_target

    def set_volume(self, volume: float) -> None:
        self._volume = float(np.clip(volume, 0.0, 1.0))

    def set_speed(self, speed: float) -> None:
        self._rate_target = float(np.clip(speed, 0.6, 1.4))

    # ------------------------------------------------------------------
    def _ensure_stream(self) -> None:
        if self._stream is not None:
            return
        try:
            import sounddevice as sd
        except Exception as exc:  # pragma: no cover - depends on host
            self._error = f"sounddevice is not available: {exc}"
            raise RuntimeError(self._error) from exc

        try:
            stream = sd.OutputStream(
                samplerate=self.sample_rate,
                channels=2,
                dtype="float32",
                blocksize=BLOCK,
                latency="high",
                callback=self._callback,
            )
            stream.start()
        except Exception as exc:  # pragma: no cover - depends on host
            self._error = f"Audio output could not be opened: {exc}"
            raise RuntimeError(self._error) from exc

        self._sd = sd
        self._stream = stream
        self._error = None

    def play(self) -> None:
        if self._current is None:
            return
        self._ensure_stream()
        self._playing = True

    def pause(self) -> None:
        """Stop the stream but keep the current loop position."""
        if not self._playing and self._stream is None:
            return
        self._playing = False
        self._close_stream()
        self._gain = 0.0

    def stop(self) -> None:
        """Stop the stream and rewind the loop to its beginning."""
        self._playing = False
        self._close_stream()
        self._gain = 0.0
        with self._lock:
            self._pos = 0.0
            self._pending = None
            self._next = None
            self._next_pos = 0.0
            self._fade_total = 0
            self._fade_pos = 0

    def toggle(self) -> bool:
        if self._playing:
            self.pause()
        else:
            self.play()
        return self._playing

    def _close_stream(self) -> None:
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    def close(self) -> None:
        self.stop()

    # ------------------------------------------------------------------
    def set_track(self, track: RenderedTrack) -> None:
        """Load a track.  If audio is running, it cross-fades in."""
        with self._lock:
            if self._current is None or self._stream is None or not self._playing:
                self._current = track
                self._pos = 0.0
                self._pending = None
                self._next = None
                self._fade_total = 0
                self._fade_pos = 0
            else:
                self._pending = track

    def position_seconds(self) -> float:
        track = self._current
        if track is None:
            return 0.0
        return (self._pos % track.loop_frames) / self.sample_rate

    def position_fraction(self) -> float:
        track = self._current
        if track is None or track.loop_frames <= 0:
            return 0.0
        return (self._pos % track.loop_frames) / track.loop_frames

    def snapshot(self, frames: int = 2048) -> np.ndarray:
        """Return the current mono window without advancing playback."""
        track = self._current
        n = int(frames)
        if track is None:
            return np.zeros(n, dtype=np.float32)
        buf = track.audio
        count = buf.shape[0]
        if count == 0:
            return np.zeros(n, dtype=np.float32)
        idx = (self._pos + np.arange(n, dtype=np.float64)) % count
        i0 = idx.astype(np.int64)
        i1 = (i0 + 1) % count
        frac = idx - i0
        left = buf[i0, 0] * (1.0 - frac) + buf[i1, 0] * frac
        right = buf[i0, 1] * (1.0 - frac) + buf[i1, 1] * frac
        return ((left + right) * 0.5).astype(np.float32)

    # ------------------------------------------------------------------
    @staticmethod
    def _read(buf: np.ndarray, pos: float, frames: int,
              rate: float) -> tuple[np.ndarray, float]:
        count = buf.shape[0]
        if count == 0:
            return np.zeros((frames, 2), dtype=np.float32), 0.0
        indices = pos + rate * np.arange(frames, dtype=np.float64)
        wrapped = np.mod(indices, count)
        i0 = wrapped.astype(np.int64)
        i1 = (i0 + 1) % count
        frac = (wrapped - i0).astype(np.float32)
        mono = buf[i0] * (1.0 - frac[:, None]) + buf[i1] * frac[:, None]
        new_pos = float(np.mod(pos + rate * frames, count))
        return mono.astype(np.float32), new_pos

    def _callback(self, outdata, frames, time_info, status) -> None:  # noqa: ANN001
        try:
            out = np.zeros((frames, 2), dtype=np.float32)
            self._gain += ((self._volume if self._playing else 0.0) - self._gain) * 0.16
            self._rate += (self._rate_target - self._rate) * 0.08
            rate = float(self._rate)

            current = self._current
            if current is not None and current.loop_frames > 0:
                old, self._pos = self._read(
                    current.audio, self._pos, frames, rate
                )
                out[:] = old

                # Only start a new crossfade when no crossfade is running: a
                # retarget in the middle of A->B queues for after B, instead
                # of jumping the mix back to A.  State writes stay on the
                # audio thread except _pending, which is guarded by _lock.
                pending = self._pending
                if pending is not None and self._next is None:
                    with self._lock:
                        if self._pending is pending:
                            self._pending = None
                            self._next = pending
                            self._next_pos = 0.0
                            self._fade_total = max(1, int(CROSSFADE_SECONDS * self.sample_rate))
                            self._fade_pos = 0

                if self._next is not None:
                    new, self._next_pos = self._read(
                        self._next.audio, self._next_pos, frames, rate
                    )
                    remaining = self._fade_total - self._fade_pos
                    n_fade = min(frames, max(0, remaining))
                    if n_fade > 0:
                        w = (
                            np.arange(n_fade, dtype=np.float32) + self._fade_pos
                        ) / float(self._fade_total)
                        out[:n_fade] = old[:n_fade] * (1.0 - w[:, None]) + new[:n_fade] * w[:, None]
                        out[n_fade:] = new[n_fade:]
                        self._fade_pos += n_fade
                    else:
                        out[:] = new
                    if self._fade_pos >= self._fade_total:
                        self._current = self._next
                        self._next = None
                        self._pos = self._next_pos
                        self._next_pos = 0.0
                        self._fade_total = 0
                        self._fade_pos = 0

            out *= self._gain
            np.clip(out, -1.0, 1.0, out=out)
            outdata[:] = out
        except Exception as exc:
            self._error = f"Audio callback error: {exc}"
            self._playing = False
            outdata.fill(0.0)
