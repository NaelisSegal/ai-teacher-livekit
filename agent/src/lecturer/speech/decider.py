"""The voice decider: plain code that owns the one speech queue.

Everything the lecturer says goes through here, one sentence at a time. Each
sentence's board changes are sent at the moment its audio starts.

The live teacher (`teacher.py`) writes into this queue a few sentences ahead of
the voice. It listens for what has been said, and can take back what it wrote
that has not been said yet.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from livekit.agents import tokenize

from ..room.board import board_events
from ..room.events import ClassEvents
from ..room.floor import Floor
from ..room.groups import Groups
from ..room.pictures import Pictures
from ..room.polls import Polls
from ..room.react import Reactions
from ..room.screen import ScreenShare
from ..room.stage import Stage, stage_events
from ..script.deck import load_deck
from ..script.lesson import Segment
from ..script.steps import MADE_VERBS, SCREEN_VERBS, STAGE_VERBS, Step
from .voice import WORDS_PER_SECOND, Clip, Voice

logger = logging.getLogger("lecturer.decider")

_sentences = tokenize.basic.SentenceTokenizer(min_sentence_len=12)

WATCHING = "Watching the video"
# A step inside a sentence is sent this long before its words: what is talked about
# should be there as the words begin, and never after them.
CUE_LEAD_MS = 120
IN_GROUPS = "Working in groups"


@dataclass
class Cue:
    """Steps written inside a sentence: done at a place in its words."""

    at: int  # how many characters of the sentence come before it
    steps: list[Step]
    done: bool = False


def cue_ms(clip: Any, text: str, at: int) -> float:
    """When, from the start of a sentence's audio, the words at place `at` begin.

    From the voice's own word timings where it gives them. Otherwise worked out from
    how far through the words the place is: speech is even enough for that to land
    within a word or two. While the audio is still being made, its length is a guess
    from the number of words, so this is asked again as the moment comes near."""
    known = clip.at_ms(at) if hasattr(clip, "at_ms") else None
    if known is None:
        length = clip.duration_ms
        if not clip.ready:
            length = max(length, len(text.split()) / WORDS_PER_SECOND * 1000)
        known = length * min(at, len(text)) / max(len(text), 1)
    return max(known - CUE_LEAD_MS, 0.0)


@dataclass
class Utterance:
    """One thing in the speech queue: a sentence with its board changes, or a pause."""

    text: str = ""
    board: list[Step] = field(default_factory=list)  # done as the sentence begins
    cues: list[Cue] = field(default_factory=list)  # done part-way through it
    pause: float = 0.0
    pause_text: str = ""
    source: str = "script"  # script | writer | ready | answer | invite
    pos: tuple[str, int] | None = None  # plan position: segment id, step number
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    clip: Clip | None = None
    retried: bool = False  # text-to-speech has already been tried twice
    done: asyncio.Future[None] | None = None  # set when it has been said (or given up on)
    hold_after: str = ""  # a hold to start the moment this has been said
    asked: float | None = None  # when the question this answers was typed
    tag: Any = None  # whoever wrote it may hang something here; the decider ignores it
    watching: bool = False  # the pause is time to watch a video, so it is never shortened
    split: Step | None = None  # the pause is time in groups, which this step sets up
    closes: str = ""  # it ends the wait with this id: the `stop` or `regroup` after it
    begun: bool = False  # it was started once and cut off, and is waiting to be said again


def utterances_from_steps(
    steps: list[Step], segment_id: str, source: str = "script"
) -> list[Utterance]:
    out: list[Utterance] = []
    last_say: Utterance | None = None
    for n, step in enumerate(steps):
        pos = (segment_id, n)
        if step.verb == "say":
            said = [
                Utterance(text=sentence, source=source, pos=pos)
                for sentence in _sentences.tokenize(step.text)
            ]
            out.extend(said)
            last_say = said[-1] if said else last_say
            if not said and step.inline:
                # Only steps, and no words (a live writer's slip): they are done on
                # their own, after what was said before and not during it.
                board = [inner for _, inner in step.inline]
                out.append(Utterance(board=board, source=source, pos=pos))
                last_say = None
            # Each step written inside the words goes to the sentence its place is in.
            ends, found = [], 0
            for utt in said:
                start = step.text.find(utt.text, found)
                start = found if start < 0 else start  # (the splitter tidied the spaces)
                found = start + len(utt.text)
                ends.append((start, found))
            for at, inner in step.inline if said else []:
                n = next((i for i, (_, end) in enumerate(ends) if at < end), len(said) - 1)
                place = min(max(at - ends[n][0], 0), len(said[n].text))
                if place == 0:
                    said[n].board.append(inner)  # as the sentence begins
                elif said[n].cues and said[n].cues[-1].at == place:
                    said[n].cues[-1].steps.append(inner)
                else:
                    said[n].cues.append(Cue(place, [inner]))
        elif step.verb == "pause":
            out.append(Utterance(pause=step.seconds, pause_text=step.text, source=source, pos=pos))
            last_say = None
        elif step.verb == "play" and step.seconds > 0:
            # Time to watch: the video starts after the sentence before it, nothing is
            # said while it plays, and it is stopped when the time is up.
            out.append(
                Utterance(
                    board=[step],
                    pause=step.seconds,
                    pause_text=WATCHING,
                    source=source,
                    pos=pos,
                    watching=True,
                )
            )
            out.append(Utterance(board=[Step("stop")], source=source, pos=pos, closes=out[-1].id))
            last_say = None
        elif step.verb == "split" and step.style != "one":
            # The whole class goes into groups after the sentence before this, the main
            # lecturer waits while they work, and then everyone is brought back.
            out.append(
                Utterance(
                    pause=step.seconds,
                    pause_text=IN_GROUPS,
                    source=source,
                    pos=pos,
                    watching=True,
                    split=step,
                )
            )
            out.append(
                Utterance(board=[Step("regroup")], source=source, pos=pos, closes=out[-1].id)
            )
            last_say = None
        elif last_say is not None and step.verb not in ("title", "clear"):
            # As written: after any step inside the sentence's words. (Those come part
            # of the way through it, and this was written after them.)
            if last_say.cues:
                last_say.cues[-1].steps.append(step)
            else:
                last_say.board.append(step)
        else:
            # A new page never rides on the sentence before it.
            last_say = None
            if not (out and not out[-1].text and not out[-1].pause):
                out.append(Utterance(source=source, pos=pos))
            out[-1].board.append(step)
    return out


class VoiceDecider:
    def __init__(
        self,
        voice: Voice,
        events: ClassEvents,
        *,
        screen: ScreenShare | None = None,
        prefetch: int = 2,
        gap_ms: int = 120,
        pause_scale: float = 1.0,
        watch_scale: float = 1.0,
        voice_speed: float = 1.0,
    ) -> None:
        """`voice_speed`: a pretend voice that says a sentence faster than its length
        (a simulated class) says how many times faster, so that steps inside the
        sentence keep their place in it."""
        self._voice = voice
        self._voice_speed = voice_speed
        self._events = events
        self._screen = screen
        self._screen_steps: asyncio.Queue[Step] = asyncio.Queue()
        self.floor: Floor | None = None  # set once the floor exists; it needs us too
        self.reactions: Reactions | None = None
        self.polls: Polls | None = None
        self.pictures: Pictures | None = None  # makes pictures, if there is an image model
        self.drawings: Pictures | None = None  # draws diagrams, if there is a drawing model
        self.groups: Groups | None = None  # splits the class into groups
        self.folder = ""  # the lesson's own folder: where a file named without one is
        self.deck = ""  # the lesson's own deck, loaded when a slide is first asked for
        self._side_tasks: set[asyncio.Task[None]] = set()
        self._screen_worker: asyncio.Task[None] | None = None
        self._queue: deque[Utterance] = deque()
        self._wake = asyncio.Event()
        self._idle = asyncio.Event()
        self._idle.set()
        self._prefetch_n = prefetch
        self._gap = gap_ms / 1000
        self._pause_scale = pause_scale
        # A video takes as long as it takes, so time to watch one is not shortened with
        # the thinking pauses. Only a simulated class, with no real video, changes this.
        self._watch_scale = watch_scale
        self._segment: str | None = None
        self._titles: dict[str, str] = {}
        self._calculators: dict[str, bool] = {}
        self._skip_pause = asyncio.Event()
        self._skip_groups = asyncio.Event()  # ends time in groups, and nothing else does
        self._may_speak = asyncio.Event()
        self._may_speak.set()
        self._holds: set[str] = set()
        # Set when a hold cut the sentence being spoken. Read after the cut, because
        # the hold itself may already be over by then (a student who leaves and is
        # back within a moment), and the sentence must still be said again.
        self._cut_by_hold = False
        self._hold_changed = asyncio.Event()  # wakes a thinking pause when a hold starts
        # Told what happens to each utterance: "start" (the sentence begins), "heard"
        # (it was said to the end), "pause" and "pause.end" (a thinking pause; the
        # second comes with `early` and `waited`).
        self.listeners: list[Callable[[str, Utterance, dict[str, Any]], None]] = []

    # -- the queue ----------------------------------------------------------------

    def enqueue(self, *utterances: Utterance) -> None:
        self._queue.extend(utterances)
        self._idle.clear()
        self._wake.set()
        self._prefetch()

    def enqueue_segment(self, segment: Segment) -> None:
        self.name_segment(segment.id, segment.title, calculator=segment.calculator)
        self.enqueue(*utterances_from_steps(segment.steps, segment.id))

    def name_segment(self, segment_id: str, title: str, *, calculator: bool = False) -> None:
        """Give the title shown to the class while utterances of this segment play, and
        whether its students are offered the calculator."""
        self._titles[segment_id] = title
        self._calculators[segment_id] = calculator

    def unspoken(self, source: str) -> list[Utterance]:
        """What is waiting from this source and has not been started.

        The step that ends a wait already under way (the `stop` after time to watch a
        video, the `regroup` after time in groups) is not counted: the wait began, so
        it must still be ended, whatever is written in place of what followed it."""
        queued = {u.id for u in self._queue}
        return [
            u
            for u in self._queue
            if u.source == source and not u.begun and not (u.closes and u.closes not in queued)
        ]

    def drop_unspoken(self, source: str) -> list[Utterance]:
        """Take back everything from this source that has not been started, in order.

        A sentence that was cut off and is waiting to be said again stays: the class
        has already seen what it wrote on the board."""
        dropped = self.unspoken(source)
        if dropped:
            gone = {id(u) for u in dropped}
            self._queue = deque(u for u in self._queue if id(u) not in gone)
            for utt in dropped:
                if utt.clip is not None:
                    utt.clip.cancel()
            self._prefetch()
        return dropped

    def clear(self) -> None:
        """Take back everything that is waiting, whoever wrote it."""
        for utt in self._queue:
            if utt.clip is not None:
                utt.clip.cancel()
            if utt.done is not None and not utt.done.done():
                utt.done.set_result(None)
        self._queue.clear()

    def _tell(self, what: str, utt: Utterance, **info: Any) -> None:
        for listener in self.listeners:
            try:
                listener(what, utt, info)
            except Exception:
                logger.exception("a listener failed on %s", what)

    def _prefetch(self) -> None:
        """Start making audio for the next few sentences."""
        ahead = 0
        for utt in self._queue:
            if not utt.text:
                continue
            if utt.clip is None:
                utt.clip = self._voice.prepare(utt.text)
            ahead += 1
            if ahead >= self._prefetch_n:
                break

    async def wait_until_idle(self) -> None:
        await self._idle.wait()

    def interject(
        self, text: str, *, then_hold: str = "", source: str = "ready"
    ) -> asyncio.Future[None]:
        """Say this next, after the sentence being spoken. The result is ready once
        it has been said. Used for ready lines such as "Sam, go ahead".

        `then_hold` starts a hold the moment it has been said, so that the next
        sentence of the lesson does not begin before the student does."""
        done: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        ready = Utterance(text=text, source=source, done=done, hold_after=then_hold)
        self._queue.appendleft(ready)
        self._idle.clear()
        self._wake.set()
        return done

    def _from_steps(self, steps: list[Step], source: str, asked: float | None) -> list[Utterance]:
        utterances = utterances_from_steps(steps, "", source)
        for utt in utterances:
            utt.pos = None  # not part of the lesson's plan
        if utterances and asked is not None:
            first = next((u for u in utterances if u.text), utterances[0])
            first.asked = asked
        return utterances

    def interject_steps(
        self, steps: list[Step], *, source: str, asked: float | None = None
    ) -> None:
        """Perform these steps next, after the sentence being spoken, then carry on."""
        for utt in reversed(self._from_steps(steps, source, asked)):
            self._queue.appendleft(utt)
        self._idle.clear()
        self._wake.set()
        self._prefetch()

    def enqueue_steps(self, steps: list[Step], *, source: str) -> None:
        """Perform these steps after everything already waiting."""
        self.enqueue(*self._from_steps(steps, source, None))

    def hold(self, reason: str = "hold") -> None:
        """Stop speaking now and say nothing more until every hold is lifted.

        Holds are kept by reason (an empty room, a student with the floor, a
        moderator's pause), so lifting one does not undo another. The sentence that
        was cut off is said again from its start afterwards.
        """
        self._holds.add(reason)
        self._cut_by_hold = True
        self._may_speak.clear()
        self._voice.stop()
        self._hold_changed.set()

    def resume(self, reason: str = "hold") -> None:
        self._holds.discard(reason)
        if not self._holds:
            self._may_speak.set()
            self._hold_changed.set()

    def held_for(self, reason: str) -> bool:
        return reason in self._holds

    def stage_changed(self, rows: list[list[dict[str, Any]]]) -> None:
        """The stage was changed by something other than a script step (a person's
        shared screen). Tell the lecturer's own screen whether it is still on it."""
        self._screen_do(Step("show", rows=rows))

    # -- running ------------------------------------------------------------------

    async def run(self) -> None:
        while True:
            if not self._queue:
                self._idle.set()
                self._wake.clear()
                await self._wake.wait()
                continue
            await self._may_speak.wait()
            if not self._queue:
                continue  # emptied while we waited (taken back, or cleared): look again
            utt = self._queue.popleft()
            self._prefetch()
            try:
                put_back = await self._perform(utt)
            except Exception:
                logger.exception("could not perform a %s sentence", utt.source)
                put_back = False
            # Unless it was put back to be said again, whoever is waiting on it may go on.
            if put_back:
                continue
            if utt.hold_after:
                self._holds.add(utt.hold_after)
                self._may_speak.clear()
            if utt.done and not utt.done.done():
                utt.done.set_result(None)

    def _step_events(
        self, steps: list[Step], sentence_ms: float | None = None
    ) -> list[dict[str, Any]]:
        """The events for a sentence's board and stage steps. Screen steps are started
        here too: they take a moment, so they run beside the sentence, not before it."""
        out: list[dict[str, Any]] = []
        scratch: Stage | None = None
        steps = list(steps)
        readied = False
        i = 0
        while i < len(steps):
            step = steps[i]
            i += 1
            if not readied and step.verb in ("slide", "step", "show", "newslide"):
                # Asking for a slide is asking for the class to see it: the lesson's
                # deck is loaded and put on the stage first, if it is not there.
                try:
                    first = self._slides_first(step, scratch or self._events.stage)
                except ValueError as e:
                    self._not_done(step, str(e))
                    continue
                if first:
                    steps[i - 1 : i - 1] = first
                    readied, i = True, i - 1
                    continue
            if step.verb in SCREEN_VERBS:
                self._screen_do(step)
            elif step.verb == "poll":
                if self.polls is not None:
                    if step.style == "close":
                        self._after(self.polls.close())
                    else:
                        self._after(self.polls.open(step.text, step.options))
            elif step.verb == "mic":
                if self.floor is not None:
                    self._after(self.floor.set_mode(step.style, step.text))
            elif step.verb in ("split", "regroup"):
                if self.groups is None:
                    self._events.note("step_failed", verb=step.verb, error="no groups here")
                elif step.verb == "regroup":
                    self.groups.coming_back()
                    self._after(self.groups.close(step.text))
                else:  # one student taken aside, while the class goes on
                    self._after(self._aside(step))
            elif step.verb in MADE_VERBS and self._maker(step) is None:
                # No model for it: the lesson goes on without the picture.
                what = "image" if step.verb == "generate" else "drawing"
                logger.warning("skipped a picture: no %s model is set", what)
                self._events.note("step_failed", verb=step.verb, error=f"no {what} model")
            elif step.verb in STAGE_VERBS or step.on == "slide":
                if step.verb == "show":
                    self._screen_do(step)  # the screen takes the shape of its pane
                try:
                    # Worked out against a copy that each event is applied to, so that
                    # `slides:` then `slide: 2` on one sentence lands on the new deck.
                    if scratch is None:
                        scratch = Stage.from_snapshot(self._events.stage.snapshot())
                    made = stage_events(step, scratch, sentence_ms, self.folder)
                    for ev in made:
                        scratch.apply(ev)
                    out.extend(made)
                except Exception as e:  # for example a deck that does not exist
                    # A ValueError is in words the teacher can use.
                    self._not_done(step, str(e), tell=isinstance(e, ValueError))
                    continue
            else:
                try:
                    out.extend(board_events(step, sentence_ms, self.folder))
                    if (
                        step.verb == "point"
                        and not step.id
                        and (scratch or self._events.stage).pointer
                    ):
                        clear_pointer = {"type": "slides.point", "name": ""}
                        out.append(clear_pointer)
                        if scratch is not None:
                            scratch.apply(clear_pointer)
                except ValueError as e:
                    logger.warning("skipped %s: %s", step.verb, e)
                    self._events.note("step_failed", verb=step.verb, error=str(e))
                    continue
            if step.verb in MADE_VERBS and (maker := self._maker(step)) is not None:
                maker.make(step.id, step.text, step.on)
        return out

    def _not_done(self, step: Step, why: str, tell: bool = True) -> None:
        """A step could not be done. The class goes on, and the teacher may be told."""
        logger.warning("skipped %s: %s", step.verb, why)
        self._events.note("step_failed", verb=step.verb, error=why)
        if tell:
            self._tell("step.failed", Utterance(), verb=step.verb, why=why)

    def _slides_first(self, step: Step, stage: Stage) -> list[Step]:
        """What has to be done before a step that needs the slides: loading the
        lesson's deck, and putting the slides on the stage.

        A slide made in class needs the deck too: it goes at the end of it. Made with
        no deck loaded it would be a deck of its own, and the lesson's slides could
        then not be reached. Raises ValueError if the step needs a deck that cannot be
        loaded."""
        panes = [pane["source"] for row in stage.rows for pane in row]
        shows = step.verb == "show" and any(p["source"] == "slides" for r in step.rows for p in r)
        first: list[Step] = []
        if stage.deck is None and self.deck and (shows or step.verb != "show"):
            try:
                load_deck(self.deck)
            except Exception as e:
                why = str(e) if isinstance(e, ValueError) else "its file could not be read"
                why = f"the lesson's slides ({self.deck}) could not be loaded: {why}"
                if step.verb in ("slide", "step"):
                    raise ValueError(why) from e
                # Showing the stage, or making a slide, can still be done without them.
                logger.warning("%s", why)
                self._events.note("step_failed", verb="slides", error=why)
                self._tell("step.failed", Utterance(), verb="slides", why=why)
                return []
            first.append(Step("slides", text=self.deck))
        if step.verb in ("slide", "step") and "slides" not in panes and (stage.deck or first):
            first.append(Step("show", rows=[[{"source": "slides"}]]))
        return first

    def _maker(self, step: Step) -> Pictures | None:
        """What makes this step's picture: the image model, or the drawing model."""
        return self.pictures if step.verb == "generate" else self.drawings

    async def _aside(self, step: Step) -> None:
        assert self.groups is not None
        why = await self.groups.aside(step, list(self._events.said))
        if why:
            self._events.note("split_failed", why=why)
            self._tell("split.failed", Utterance(), why=why)

    def _after(self, coro: Any) -> None:
        """Run something beside the sentence it belongs to."""
        task = asyncio.create_task(coro)
        self._side_tasks.add(task)
        task.add_done_callback(self._side_tasks.discard)

    def _screen_do(self, step: Step) -> None:
        """Queue a step for the shared screen. They run one at a time, in order, so
        that tabs are opened in the order the script names them."""
        self._screen_steps.put_nowait(step)
        if self._screen_worker is None or self._screen_worker.done():
            self._screen_worker = asyncio.create_task(self._screen_work())

    async def _screen_work(self) -> None:
        while not self._screen_steps.empty():
            step = self._screen_steps.get_nowait()
            try:
                if self._screen is None:
                    raise RuntimeError("this class has no shared screen")
                if step.verb == "show":
                    rows = step.rows
                    with_screen = [r for r in rows if any(p["source"] == "screen" for p in r)]
                    if with_screen:
                        await self._screen.set_shape(len(with_screen[0]), len(rows))
                    else:
                        await self._screen.hide()
                elif step.verb == "open":
                    await self._screen.open(step.text)
                elif step.verb == "prepare":
                    await self._screen.prepare(step.text)
                elif step.verb == "tab":
                    await self._screen.switch(step.amount)
                else:
                    await self._screen.scroll(step.amount)
            except Exception as e:
                logger.warning("shared screen: %s", e)
                self._events.note("screen_failed", verb=step.verb, error=str(e))

    async def _perform(self, utt: Utterance) -> bool:
        """Say and show one utterance. True if it was put back to be said again."""
        first: list[dict[str, Any]] = []
        if utt.pos and utt.pos[0] != self._segment:
            first.append(
                {
                    "type": "plan",
                    "segment": utt.pos[0],
                    "title": self._titles.get(utt.pos[0], ""),
                    "calculator": self._calculators.get(utt.pos[0], False),
                }
            )

        if utt.text:
            clip = utt.clip or self._voice.prepare(utt.text)
            ready_in_time = False
            # The steps inside the sentence, done beside it, and how it ended for them.
            cues: asyncio.Task[None] | None = None
            over = asyncio.Event()
            again: list[bool] = []

            async def show(dur: float | None) -> None:
                """Send the sentence and its board and stage changes."""
                say: dict[str, Any] = {
                    "type": "say",
                    "id": utt.id,
                    "text": utt.text,
                    "source": utt.source,
                }
                if utt.pos:
                    say["pos"] = list(utt.pos)
                    self._segment = utt.pos[0]
                if dur:
                    say["dur_ms"] = round(dur)
                await self._events.emit(*first, say, *self._step_events(utt.board, dur))

            async def on_start() -> None:
                nonlocal ready_in_time, cues
                ready_in_time = clip.ready
                if utt.asked is not None:
                    waited = round((time.monotonic() - utt.asked) * 1000)
                    self._events.note("answer_began", ms_after_question=waited)
                await show(clip.duration_ms if clip.ready else None)
                self._tell("start", utt)
                if utt.cues:
                    cues = asyncio.create_task(self._cues(utt, clip, over, again))

            self._cut_by_hold = False
            played = await self._voice.play(clip, on_start)
            if cues is not None:
                # The sentence is over. Steps it did not reach are done now, unless it
                # was cut off by a hold and will be said again: then they wait for that.
                if not played.completed and self._cut_by_hold:
                    again.append(True)
                over.set()
                await cues
            self._events.note(
                "tts",
                id=utt.id,
                chars=len(utt.text),
                first_audio_ms=round(clip.first_audio_ms)
                if clip.first_audio_ms is not None
                else None,
                audio_ms=round(clip.duration_ms),
                ready_before_needed=ready_in_time,
                failed=played.failed,
            )
            if played.completed:
                await self._events.emit({"type": "heard", "id": utt.id})
                self._tell("heard", utt)
                await asyncio.sleep(self._gap)
            elif not played.started and not played.failed:
                # Stopped before a sound was made and before anything was shown.
                # Put it back whole, to be said when the hold is lifted.
                utt.clip = clip
                self._queue.appendleft(utt)
                return True
            elif played.failed and not played.started and not utt.retried:
                # Text-to-speech gave nothing. Try once more before going without.
                logger.warning("text-to-speech failed for a %s sentence, trying again", utt.source)
                utt.retried = True
                utt.clip = None
                self._queue.appendleft(utt)
                return True
            elif played.failed and not played.started:
                # No voice for this sentence. Show it anyway and leave time to read
                # it, so the class is not rushed through a board nobody explained.
                logger.error("no voice for a %s sentence; showing it as a caption only", utt.source)
                self._events.note("voice_failed", id=utt.id)
                await show(None)
                self._tell("start", utt)
                reading = 1 + len(utt.text.split()) / 2.5
                cues = asyncio.create_task(
                    self._cues(utt, clip, over, again, reading * 1000 * self._voice_speed)
                )
                await asyncio.sleep(reading)
                over.set()
                await cues
                await self._events.emit({"type": "cut", "id": utt.id, "heard_ms": 0})
                self._tell("heard", utt)  # read as a caption, which is the best there is
            else:
                await self._events.emit(
                    {"type": "cut", "id": utt.id, "heard_ms": round(played.played_ms)}
                )
                if self._cut_by_hold:
                    # Say it again after the hold. Its board and stage steps were
                    # already sent when it started, so they are not repeated.
                    again = Utterance(
                        text=utt.text,
                        pause=utt.pause,
                        pause_text=utt.pause_text,
                        source=utt.source,
                        pos=utt.pos,
                        done=utt.done,
                        hold_after=utt.hold_after,
                        tag=utt.tag,
                        begun=True,
                        cues=[cue for cue in utt.cues if not cue.done],
                    )
                    self._queue.appendleft(again)
                    return True
        elif utt.board or first:
            if utt.pos:
                self._segment = utt.pos[0]
            await self._events.emit(*first, *self._step_events(utt.board))

        if utt.split is not None:
            # Into groups. If that cannot be done, the class carries on together.
            why = "no groups here"
            if self.groups is not None:
                why = await self.groups.open(utt.split, list(self._events.said))
            if why:
                logger.warning("the class was not split: %s", why)
                self._events.note("split_failed", why=why)
                self._tell("split.failed", utt, why=why)
                return False

        if utt.pause:
            self._tell("pause", utt)
            began = asyncio.get_running_loop().time()
            scale = self._watch_scale if utt.watching else self._pause_scale
            early = await self._pause(
                utt.pause * scale, utt.pause_text, utt.watching, groups=utt.split is not None
            )
            waited = asyncio.get_running_loop().time() - began
            self._tell("pause.end", utt, early=early, waited=waited)
        return False

    async def _cues(
        self,
        utt: Utterance,
        clip: Any,
        over: asyncio.Event,
        again: list[bool],
        length_ms: float | None = None,
    ) -> None:
        """Do the steps written inside a sentence, each as its place in the words is
        reached. Started as the sentence's audio starts.

        `over` is set when the sentence ends. What has not been reached by then is
        done at once (the class must not miss a change because a sentence was cut
        short), unless `again` says the sentence will be said again: then the rest is
        left for that. `length_ms`: for a sentence with no audio, how long it is shown.
        """
        loop = asyncio.get_running_loop()
        began = loop.time()

        def passed() -> float:
            return (loop.time() - began) * 1000 * self._voice_speed

        for cue in sorted((c for c in utt.cues if not c.done), key=lambda c: c.at):
            while not over.is_set():
                if length_ms is not None:
                    due = length_ms * cue.at / max(len(utt.text), 1)
                else:
                    due = cue_ms(clip, utt.text, cue.at)
                wait = (due - passed()) / 1000 / self._voice_speed
                if wait <= 0:
                    break
                # Not the whole wait at once: the audio's length may still be a guess.
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(over.wait(), min(wait, 0.05))
            if over.is_set() and again:
                return
            if length_ms is not None and not over.is_set():
                # A caption, with no voice to stop: a hold (someone given the floor)
                # still stops what it would show next.
                await self._may_speak.wait()
            cue.done = True
            left = max((length_ms or clip.duration_ms) - passed(), 0) or None
            try:
                await self._events.emit(*self._step_events(cue.steps, left))
            except Exception:
                logger.exception("could not perform a step inside a %s sentence", utt.source)

    async def _pause(
        self, seconds: float, text: str, watching: bool = False, groups: bool = False
    ) -> bool:
        """A thinking pause, time to watch a video, or time in groups. A hold stops its
        clock; it runs on when the hold lifts. True if it was cut short.

        Time in groups has an end signal of its own. A student pressing done, or the
        teacher writing something, ends a thinking pause; neither may call a whole
        class back from its groups."""
        left = seconds
        if self.reactions is not None and not groups:
            self.reactions.begin_task()
        ended = self._skip_groups if groups else self._skip_pause
        ended.clear()
        loop = asyncio.get_running_loop()
        while left > 0.05 and not ended.is_set():
            await self._may_speak.wait()
            if groups and self.groups is not None and not self.groups.open_now:
                break  # the groups have all ended
            pause: dict[str, Any] = {"type": "pause", "seconds": round(left, 1), "text": text}
            if watching:
                pause["watching"] = True
            # Cleared before the event is sent, so that a hold that begins while it is
            # being sent is not missed.
            self._hold_changed.clear()
            await self._events.emit(pause)
            began = loop.time()
            skip = asyncio.ensure_future(ended.wait())
            hold = asyncio.ensure_future(self._hold_changed.wait())
            done, _ = await asyncio.wait(
                {skip, hold}, timeout=left, return_when=asyncio.FIRST_COMPLETED
            )
            skip.cancel()
            hold.cancel()
            left -= loop.time() - began
            if hold not in done:
                break  # the time is up, or the pause was ended
            # A hold began (or began and ended): wait until the voice may go on, then
            # the rest of the pause runs.
        await self._events.emit({"type": "pause.end"})
        return ended.is_set()

    def end_pause(self) -> None:
        """Cut a thinking pause short."""
        self._skip_pause.set()

    def end_groups_wait(self) -> None:
        """Every group has ended: the main class need not wait out the time."""
        self._skip_groups.set()
