"""The lecturer's voice: one audio track, played one clip at a time.

A clip is one sentence. It can be prepared ahead of time, so the next sentence is
ready when the current one ends, and it can be stopped at once.

With no voice set (CH_TTS), the lecturer has none: `SilentVoice` shows each sentence
as a caption for about as long as it would take to say, so that the class keeps its
pace.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

from livekit import rtc
from livekit.agents import tts
from livekit.agents.types import USERDATA_TIMED_TRANSCRIPT

logger = logging.getLogger("lecturer.voice")

# Scripts written without spaces between words (Thai, Lao, Burmese, Khmer, Japanese,
# Chinese): each character counts as a word, which is how voices time them.
_UNSPACED = (
    "\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
)
_WORD = re.compile(rf"[{_UNSPACED}]|[^\W_{_UNSPACED}]+(?:'[^\W_{_UNSPACED}]+)*")
MOST_SKIPPED = 4  # words of the text a timed word may be ahead of the last one found


def _words(text: str) -> list[tuple[str, int]]:
    """The words of a text, without case or punctuation, and where each begins."""
    text = text.replace("\u2019", "'")
    return [(m[0].casefold(), m.start()) for m in _WORD.finditer(text)]


@dataclass
class Clip:
    text: str
    requested_at: float = field(default_factory=time.perf_counter)
    first_audio_at: float | None = None
    duration_ms: float = 0.0
    error: BaseException | None = None
    # Where each word begins, when the voice says so (some LiveKit voices give word
    # timings, many do not): how many characters of the text come before the word, and
    # its moment in the audio, in ms. Filled in as the audio arrives.
    words: list[tuple[int, float]] = field(default_factory=list)
    _next: int = 0  # the word of the text that the next timed word should be
    _unplaced: int = 0  # timed words since the last one that was found in the text
    _frames: asyncio.Queue[rtc.AudioFrame | None] = field(default_factory=asyncio.Queue)
    _done: asyncio.Event = field(default_factory=asyncio.Event)
    _task: asyncio.Task[None] | None = None

    @property
    def ready(self) -> bool:
        """True once all of the clip's audio has been made."""
        return self._done.is_set()

    @property
    def first_audio_ms(self) -> float | None:
        """Time from asking for speech to the first audio arriving."""
        if self.first_audio_at is None:
            return None
        return (self.first_audio_at - self.requested_at) * 1000

    def cancel(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()

    def timed(self, word: str, start: object) -> None:
        """The voice says when a word begins (seconds into the audio).

        Words are matched to the text in order, whole words only. A voice may give a
        word as it says it, not as it was written ("two" for "2"), and then it is not
        in the text at that place. It must not be taken for the same word further on:
        what is shown there would come seconds early. So a word is looked for only a
        little ahead, by one word more than have gone unfound since the last match.
        What is said for a number written in figures may be many words, so those are
        not counted: the next word is looked for just after the number. If the place is lost, no more words are timed, and the rest of the sentence
        goes by its length."""
        said = [w for w, _ in _words(word)]
        if not said or not isinstance(start, int | float):
            return
        number = self._next  # past the number written here, if there is one
        while number < len(self._written) and any(c.isdigit() for c in self._written[number][0]):
            number += 1
        for at in range(self._next, number + min(self._unplaced + 1, MOST_SKIPPED) + 1):
            here = self._written[at : at + len(said)]
            if [w for w, _ in here] == said:
                self.words.append((here[0][1], float(start) * 1000))
                self._next, self._unplaced = at + len(said), 0
                return
        if number == self._next:
            self._unplaced += 1
        elif not self.words or self.words[-1][0] < self._written[self._next][1]:
            # The first word that is not in the text, where a number comes next: it is
            # the number, as it is said.
            self.words.append((self._written[self._next][1], float(start) * 1000))

    @cached_property
    def _written(self) -> list[tuple[str, int]]:
        return _words(self.text)

    def at_ms(self, chars: int) -> float | None:
        """The moment in the audio when the words after the first `chars` characters
        of the text begin, if the voice has said. None if it has not (yet)."""
        for found, ms in self.words:
            if found >= chars:
                return ms
        return None


@dataclass
class Played:
    completed: bool
    played_ms: float
    started: bool = True  # False if not one frame of audio was played
    failed: bool = False  # text-to-speech gave an error


class Voice:
    def __init__(self, room: rtc.Room, engine: tts.TTS) -> None:
        self._room = room
        self._tts = engine
        self._source = rtc.AudioSource(engine.sample_rate, engine.num_channels, queue_size_ms=400)
        self._stop = asyncio.Event()
        self._playing = False

    async def start(self) -> None:
        track = rtc.LocalAudioTrack.create_audio_track("lecturer-voice", self._source)
        options = rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
        await self._room.local_participant.publish_track(track, options)

    def prepare(self, text: str) -> Clip:
        """Start making the audio for a sentence. Returns at once."""
        clip = Clip(text)
        clip._task = asyncio.create_task(self._synthesize(clip))
        return clip

    def _audio(self, text: str) -> Any:
        """The voice's audio for a sentence. A voice that gives the time of each word
        gives it only when it is streamed to, so such a voice is streamed to, with the
        whole sentence at once; any other is asked for the sentence in one go."""
        caps = self._tts.capabilities
        if caps.streaming and caps.aligned_transcript:
            stream = self._tts.stream()
            stream.push_text(text)
            stream.end_input()
            return stream
        return self._tts.synthesize(text)

    async def _synthesize(self, clip: Clip) -> None:
        try:
            async with self._audio(clip.text) as stream:
                async for audio in stream:
                    frame = audio.frame
                    if clip.first_audio_at is None:
                        clip.first_audio_at = time.perf_counter()
                    clip.duration_ms += frame.duration * 1000
                    for word in frame.userdata.get(USERDATA_TIMED_TRANSCRIPT) or ():
                        clip.timed(str(word), getattr(word, "start_time", None))
                    clip._frames.put_nowait(frame)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            clip.error = e
            logger.exception(
                "text-to-speech failed for a sentence of %d characters", len(clip.text)
            )
        finally:
            clip._done.set()
            clip._frames.put_nowait(None)

    async def play(
        self, clip: Clip, on_start: Callable[[], Awaitable[None]] | None = None
    ) -> Played:
        """Play a clip to the end, or until stop() is called."""
        self._stop.clear()
        self._playing = True
        started: float | None = None
        try:
            while not self._stop.is_set():
                frame = await self._next_frame(clip)
                if frame is None:
                    break
                if started is None:
                    started = time.perf_counter()
                    if on_start:
                        await on_start()
                await self._source.capture_frame(frame)
            if started is None:
                # Stopped before any audio, or text-to-speech gave nothing. The caller
                # decides what to do: on_start has not run, so nothing was shown.
                return Played(False, 0, started=False, failed=not self._stop.is_set())
            if not self._stop.is_set():
                waiter = asyncio.ensure_future(self._source.wait_for_playout())
                stopper = asyncio.ensure_future(self._stop.wait())
                await asyncio.wait({waiter, stopper}, return_when=asyncio.FIRST_COMPLETED)
                waiter.cancel()
                stopper.cancel()
            elapsed = (time.perf_counter() - started) * 1000
            if self._stop.is_set():
                self._source.clear_queue()
                clip.cancel()
                return Played(completed=False, played_ms=min(elapsed, clip.duration_ms))
            # Audio that broke off partway was not heard in full.
            failed = clip.error is not None
            return Played(completed=not failed, played_ms=clip.duration_ms, failed=failed)
        finally:
            self._playing = False

    async def _next_frame(self, clip: Clip) -> rtc.AudioFrame | None:
        """The clip's next frame, or None at its end or when stop() is called."""
        if not clip._frames.empty():
            return clip._frames.get_nowait()
        getter = asyncio.ensure_future(clip._frames.get())
        stopper = asyncio.ensure_future(self._stop.wait())
        await asyncio.wait({getter, stopper}, return_when=asyncio.FIRST_COMPLETED)
        stopper.cancel()
        if getter.done():
            return getter.result()
        getter.cancel()
        return None

    def stop(self) -> None:
        """Stop the voice now. The clip being played is cut off."""
        if self._playing:
            self._stop.set()
            self._source.clear_queue()


WORDS_PER_SECOND = 2.6  # how long a sentence takes to say, when there is no voice


class SilentVoice:
    """No voice: each sentence takes the time it would take to say, and is heard by
    nobody. The captions and the board carry the class."""

    def __init__(self) -> None:
        self._stop = asyncio.Event()

    async def start(self) -> None:
        return None

    def prepare(self, text: str) -> Clip:
        clip = Clip(text, duration_ms=len(text.split()) / WORDS_PER_SECOND * 1000 + 300)
        clip.first_audio_at = clip.requested_at
        clip._done.set()
        return clip

    async def play(
        self, clip: Clip, on_start: Callable[[], Awaitable[None]] | None = None
    ) -> Played:
        self._stop.clear()
        if on_start:
            await on_start()
        began = time.perf_counter()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._stop.wait(), clip.duration_ms / 1000)
        if self._stop.is_set():
            return Played(False, (time.perf_counter() - began) * 1000)
        return Played(True, clip.duration_ms)

    def stop(self) -> None:
        self._stop.set()
