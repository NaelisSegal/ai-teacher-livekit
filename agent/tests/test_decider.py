"""The voice decider, with a pretend voice and room."""

import asyncio
from dataclasses import dataclass, field
from typing import Any

import pytest
from fakes import PretendVoice

from lecturer.room.board import Board
from lecturer.room.stage import Stage
from lecturer.script.steps import StepError, StepParser, parse_steps
from lecturer.speech.decider import (
    CUE_LEAD_MS,
    Utterance,
    VoiceDecider,
    cue_ms,
    utterances_from_steps,
)
from lecturer.speech.voice import Clip, SilentVoice


@dataclass
class FakeEvents:
    board: Board = field(default_factory=Board)
    stage: Stage = field(default_factory=Stage)
    sent: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    async def emit(self, *events: dict[str, Any]) -> None:
        for ev in events:
            self.sent.append(ev)
            if ev["type"].startswith("board."):
                self.board.apply(ev)

    def note(self, kind: str, **_: Any) -> None:
        self.notes.append(kind)

    def kinds(self) -> list[str]:
        return [e["type"] for e in self.sent if e["type"] not in ("plan",)]


def make(script: str, **kw: Any) -> tuple[VoiceDecider, PretendVoice, FakeEvents]:
    voice, events = PretendVoice(0.05, **kw), FakeEvents()
    decider = VoiceDecider(voice, events, gap_ms=0)  # type: ignore[arg-type]
    decider.enqueue(*utterances_from_steps(parse_steps(script), "seg"))
    return decider, voice, events


async def run(decider: VoiceDecider, during: Any = None) -> None:
    task = asyncio.create_task(decider.run())
    if during:
        await during()
    await asyncio.wait_for(decider.wait_until_idle(), timeout=5)
    task.cancel()


async def test_a_held_sentence_is_said_again_and_its_writing_is_not_repeated():
    decider, _, events = make("say: The first sentence here.\nwrite a: x = 1")

    async def during() -> None:
        await asyncio.sleep(0.02)  # mid-sentence
        decider.hold("empty room")
        await asyncio.sleep(0.05)
        assert "cut" in events.kinds()
        decider.resume("empty room")

    await run(decider, during)
    assert events.kinds() == ["say", "board.write", "cut", "say", "heard"]
    assert [ln.id for ln in events.board.lines] == ["a"]


async def test_two_holds_need_two_resumes():
    decider, _, events = make("say: The first sentence here.")
    decider.hold("empty room")
    decider.hold("floor")

    async def during() -> None:
        decider.resume("empty room")
        await asyncio.sleep(0.05)
        assert events.kinds() == []  # the floor hold still stands
        decider.resume("floor")

    await run(decider, during)
    assert events.kinds() == ["say", "heard"]


async def test_a_sentence_without_a_voice_is_tried_again_then_shown_as_a_caption():
    text = "This sentence has no voice."
    decider, voice, events = make(f"say: {text}\nwrite a: x = 1", broken={text})
    await run(decider)
    assert voice.prepared.count(text) == 2  # one retry
    assert events.kinds() == ["say", "board.write", "cut"]  # still shown, never "heard"
    assert "voice_failed" in events.notes


async def test_a_thinking_pause_keeps_its_time_through_a_hold():
    decider, _, events = make("pause: 0.3 Think.")

    async def during() -> None:
        await asyncio.sleep(0.1)
        decider.hold("empty room")
        await asyncio.sleep(0.3)  # longer than the pause itself
        assert "pause.end" not in events.kinds()  # the hold did not eat it
        decider.resume("empty room")

    await run(decider, during)
    pauses = [e["seconds"] for e in events.sent if e["type"] == "pause"]
    assert len(pauses) == 2 and pauses[0] == 0.3 and 0.1 <= pauses[1] <= 0.25
    assert events.kinds()[-1] == "pause.end"


async def test_a_sentence_cut_by_a_hold_that_ends_at_once_is_still_said_again():
    # Seen in a real class: the only student left and was back within 2 ms, as the
    # last sentence began. It was cut and never said again.
    decider, _, events = make("say: The very last sentence.")

    async def during() -> None:
        await asyncio.sleep(0.02)
        decider.hold("empty room")
        decider.resume("empty room")

    await run(decider, during)
    assert events.kinds() == ["say", "cut", "say", "heard"]


async def test_a_ready_line_is_said_next_and_can_start_a_hold():
    decider, _, events = make("say: The first sentence here.\nsay: The second sentence here.")
    said: list[str] = []

    async def during() -> None:
        await asyncio.sleep(0.02)  # during the first sentence
        await decider.interject("Ada, go ahead.", then_hold="floor")
        said.extend(e["text"] for e in events.sent if e["type"] == "say")
        await asyncio.sleep(0.15)
        # The lesson has not gone on: the floor hold began as the line ended.
        assert [e["text"] for e in events.sent if e["type"] == "say"] == said
        decider.resume("floor")

    await run(decider, during)
    assert said == ["The first sentence here.", "Ada, go ahead."]
    texts = [e["text"] for e in events.sent if e["type"] == "say"]
    assert texts[-1] == "The second sentence here."


async def test_a_reaction_is_noted_and_done_from_everyone_ends_the_pause():
    """The reaction code against the real event log's note(), which once clashed."""
    import os
    from pathlib import Path
    from types import SimpleNamespace

    from lecturer.room.events import ClassEvents
    from lecturer.room.react import Reactions

    student = SimpleNamespace(identity="a", kind=0, attributes={})
    room = SimpleNamespace(remote_participants={"a": student}, local_participant=None)
    events = ClassEvents(room, log_path=Path(os.devnull))  # type: ignore[arg-type]
    ended: list[bool] = []
    decider = SimpleNamespace(end_pause=lambda: ended.append(True))
    reactions = Reactions(room, events, decider)  # type: ignore[arg-type]

    class Stream:
        """Text arriving in pieces, as LiveKit hands it over."""

        def __init__(self, *pieces: str) -> None:
            self.pieces, self.closed = list(pieces), False

        def __aiter__(self) -> Any:
            return self

        async def __anext__(self) -> str:
            if not self.pieces:
                raise StopAsyncIteration
            return self.pieces.pop(0)

        def close(self) -> None:
            self.closed = True

    await reactions._read(Stream("do", "ne"), "a")  # type: ignore[arg-type]
    assert reactions._done == {"a"} and ended == [True]

    # A stream far longer than any reaction is dropped part-way and closed.
    huge = Stream(*["x" * 1000] * 50)
    await reactions._read(huge, "a")  # type: ignore[arg-type]
    assert huge.closed and len(huge.pieces) == 49
    events.close()


async def test_the_voice_survives_its_queue_being_emptied_during_a_hold() -> None:
    """Lines taken back while the voice is held must not stop it for good."""
    voice, events = PretendVoice(0.05), FakeEvents()
    d = VoiceDecider(voice, events, gap_ms=0)  # type: ignore[arg-type]
    d.hold("floor")
    d.enqueue(Utterance(text="One two three four five.", source="writer"))
    task = asyncio.create_task(d.run())
    await asyncio.sleep(0.05)  # waiting for the hold, with a line queued
    d.drop_unspoken("writer")
    d.resume("floor")
    await asyncio.sleep(0.1)
    assert not task.done()
    d.enqueue(Utterance(text="A later sentence.", source="writer"))
    await asyncio.sleep(0.3)
    assert any(e["type"] == "say" for e in events.sent)
    task.cancel()


async def test_with_no_voice_a_sentence_still_takes_its_time() -> None:
    voice = SilentVoice()
    clip = voice.prepare("one two three four five six seven eight nine ten eleven twelve thirteen")
    assert clip.ready and 4000 < clip.duration_ms < 6000
    clip.duration_ms = 200  # quicker, for the test
    started: list[bool] = []

    async def on_start() -> None:
        started.append(True)

    played = await voice.play(clip, on_start)
    assert started and played.completed
    stopping = asyncio.create_task(voice.play(voice.prepare("a long sentence " * 20)))
    await asyncio.sleep(0.05)
    voice.stop()
    assert not (await stopping).completed


async def test_the_calculator_is_offered_only_where_the_lesson_asks():
    import pytest

    from lecturer.script.lesson import load_segment, parse_segment, segment_from_notes

    head = "---\nid: {}\ncourse: c\ntitle: T\n{}---\nsay: Hello there.\n"
    assert parse_segment(head.format("a", "")).calculator is False  # hidden unless asked for
    assert parse_segment(head.format("a", "calculator: off\n")).calculator is False
    assert parse_segment(head.format("a", "calculator: on\n")).calculator is True
    assert segment_from_notes(head.format("a", "calculator: on\n")).calculator is True
    with pytest.raises(ValueError, match="calculator is on or off"):
        parse_segment(head.format("a", "calculator: yes\n"))
    assert load_segment("example/cone").calculator is True  # the example is a maths lesson

    # And the class is told with the lesson's title, each lesson for itself.
    voice, events = PretendVoice(0.01), FakeEvents()
    decider = VoiceDecider(voice, events, gap_ms=0)  # type: ignore[arg-type]
    decider.enqueue_segment(parse_segment(head.format("sums", "calculator: on\n")))
    decider.enqueue_segment(parse_segment(head.format("essay", "")))
    await run(decider)
    plans = [(e["segment"], e["calculator"]) for e in events.sent if e["type"] == "plan"]
    assert plans == [("sums", True), ("essay", False)]


# -- steps inside a sentence ----------------------------------------------------------------

MARKED = "title: T\nwrite a: x = 1\nsay: This line is talked about for a while and [mark: box a] marked here."


def test_steps_inside_a_say_go_to_the_sentence_their_place_is_in() -> None:
    steps = parse_steps(
        "title: T\nwrite a: x\nsay: [mark: box a] First sentence here. Second "
        "[mark: clear] sentence here. [erase: a]"
    )
    first, second = (u for u in utterances_from_steps(steps, "seg") if u.text)
    # At the very start of a sentence: with the sentence, as a step on a line after it is.
    assert [s.verb for s in first.board] == ["mark"] and not first.cues
    assert [(c.at, [s.verb for s in c.steps]) for c in second.cues] == [
        (len("Second "), ["mark"]),
        (len("Second sentence here."), ["erase"]),
    ]


async def test_a_step_inside_a_sentence_is_done_part_way_through_it() -> None:
    voice, events = PretendVoice(0.6), FakeEvents()
    decider = VoiceDecider(voice, events, gap_ms=0)  # type: ignore[arg-type]
    decider.enqueue(*utterances_from_steps(parse_steps(MARKED), "seg"))
    times: dict[str, float] = {}
    emit = events.emit

    async def timed(*sent: dict[str, Any]) -> None:
        for ev in sent:
            times.setdefault(ev["type"], asyncio.get_running_loop().time())
        await emit(*sent)

    events.emit = timed  # type: ignore[method-assign]
    await run(decider)
    assert events.kinds()[-3:] == ["say", "board.mark", "heard"]
    # Not as the sentence began (and, by the order above, not left to its end).
    assert times["board.mark"] - times["say"] > 0.1


async def test_a_sentence_cut_off_does_its_remaining_steps_when_it_is_said_again() -> None:
    voice, events = PretendVoice(1.2), FakeEvents()  # long, so the hold is well before the mark
    decider = VoiceDecider(voice, events, gap_ms=0)  # type: ignore[arg-type]
    decider.enqueue(*utterances_from_steps(parse_steps(MARKED), "seg"))

    async def during() -> None:
        while "say" not in events.kinds():
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.2)  # into the sentence, before the place of the mark
        decider.hold("empty room")
        await asyncio.sleep(0.05)
        assert "board.mark" not in events.kinds()  # left for when it is said again
        decider.resume("empty room")

    await run(decider, during)
    assert events.kinds()[-5:] == ["say", "cut", "say", "board.mark", "heard"]


def test_a_voice_that_times_its_words_places_a_step_on_its_word() -> None:
    clip = Clip("Here is the full table, row by row.")
    timings = [("Here", 0.0), ("is", 0.2), ("the", 0.3), ("full", 0.4), ("table,", 0.7)]
    for word, start in [*timings, ("row", 1.2), ("by", 1.4), ("row.", 1.5)]:
        clip.timed(word, start)
    assert clip.at_ms(clip.text.index("row by")) == 1200
    assert clip.at_ms(len(clip.text)) is None  # after the last word: when the audio ends
    assert cue_ms(clip, clip.text, clip.text.index("full")) == 400 - CUE_LEAD_MS


def _timed(text: str, spoken: str) -> Clip:
    """A clip whose voice gave each of these words, a tenth of a second apart."""
    clip = Clip(text)
    for n, word in enumerate(spoken.split()):
        clip.timed(word, n / 10)
    return clip


def test_a_number_said_as_a_word_is_not_taken_for_the_same_word_further_on() -> None:
    text = "The price is 2 dollars for the first cone, and then, as you two said, it falls."
    clip = _timed(text, text.replace("2", "two"))
    # The number itself, and what comes after it, are each on their words.
    assert clip.at_ms(text.index("2 dollars")) == 300
    assert clip.at_ms(text.index("dollars")) == 400
    assert clip.at_ms(text.index("as you")) == 1100
    assert clip.at_ms(text.index("two said")) == 1300

    # Nor for a part of another word: "ten" is in "often".
    text = "It takes 10 minutes, and often it takes more."
    clip = _timed(text, text.replace("10", "ten"))
    assert clip.at_ms(text.index("often")) == 500


def test_a_number_said_in_many_words_does_not_lose_the_place() -> None:
    text = "It cost $1,250 in all, and that was too much."
    clip = _timed(
        text, "It cost one thousand two hundred and fifty dollars in all and that was too much"
    )
    assert clip.at_ms(text.index("$1,250")) == 200
    assert clip.at_ms(text.index("in all")) == 900
    assert clip.at_ms(text.index("too much")) == 1400


def test_words_are_timed_however_the_voice_splits_or_writes_them() -> None:
    text = "It\u2019s a well-known rule: don't stop."
    clip = _timed(text, "it's a well known rule don\u2019t stop")
    assert clip.at_ms(text.index("rule")) == 400 and clip.at_ms(text.index("stop")) == 600
    clip = _timed(text, "It's a well-known rule: don't stop.")
    assert clip.at_ms(text.index("rule")) == 300
    # A word the voice gives no time for does not stop the rest being found.
    clip = _timed(text, "it's well known rule")
    assert clip.at_ms(text.index("rule")) == 300
    # Written with no spaces: a voice times each character.
    clip = _timed("\u4eca\u5929\u5f88\u597d", "\u4eca \u5929 \u5f88 \u597d")
    assert clip.at_ms(2) == 200


def test_when_the_place_is_lost_no_word_is_timed_wrongly() -> None:
    text = "One two three four five six seven eight nine ten."
    clip = _timed(text, "a b c d e f g eight nine ten")
    assert clip.at_ms(0) is None  # the sentence then goes by its length


def test_without_word_timings_a_step_is_placed_by_how_far_through_the_words_it_is() -> None:
    clip = SilentVoice().prepare("Ten words would take about four seconds to say aloud here.")
    half = cue_ms(clip, clip.text, len(clip.text) // 2)
    assert abs(half - (clip.duration_ms / 2 - CUE_LEAD_MS)) < 40


async def test_the_lesson_s_deck_is_loaded_and_shown_when_a_slide_is_first_asked_for(
    monkeypatch: Any,
) -> None:
    from pathlib import Path

    lessons = Path(__file__).resolve().parents[2] / "dev" / "checks" / "lessons"
    monkeypatch.setenv("CH_LESSONS_DIR", str(lessons))
    decider, _, events = make("say: Now look at this one. [slide: 1.2] Here it is on the slide.")
    decider.deck = "test/steps"
    await run(decider)
    seen = [kind for kind in events.kinds() if kind != "sound.play"]
    # Nobody wrote `slides:` or `show:`. Asking for a slide is asking for it to be seen.
    assert seen == [
        "say",
        "heard",
        "say",
        "slides.load",
        "stage.show",
        "slides.go",
        "slides.step",
        "heard",
    ]


async def test_a_slide_made_first_goes_after_the_lesson_s_deck(monkeypatch: Any) -> None:
    from pathlib import Path

    lessons = Path(__file__).resolve().parents[2] / "dev" / "checks" / "lessons"
    monkeypatch.setenv("CH_LESSONS_DIR", str(lessons))
    decider, _, events = make("slide: new A question\nsay: A good question.")
    decider.deck = "test/steps"
    await run(decider)
    for ev in events.sent:
        if ev["type"].startswith(("slides.", "stage.")):
            events.stage.apply(ev)
    titles = [slide["title"] for slide in events.stage.deck["slides"]]  # type: ignore[index]
    # The lesson's slides can still be reached, by the numbers the teacher was given.
    assert titles == ["The pull", "How long is it in the coil?", "A question"]
    assert events.stage.slide == 3
    assert "stage.show" not in events.kinds()  # making a slide does not put it on the stage


async def test_a_deck_that_cannot_be_loaded_is_said_and_why() -> None:
    decider, _, events = make("slide: 1\nsay: Look.")
    decider.deck = "test/not-there"
    told: list[dict[str, Any]] = []
    decider.listeners.append(lambda what, _, info: told.append({"what": what, **info}))
    await run(decider)
    failed = [t for t in told if t["what"] == "step.failed"]
    why = "the lesson's slides (test/not-there) could not be loaded: its file could not be read"
    assert failed == [{"what": "step.failed", "verb": "slide", "why": why}]

    # A new slide does not need them: it is made, and the teacher still hears why.
    told.clear()
    decider.enqueue(*utterances_from_steps(parse_steps("slide: new A question"), "seg"))
    await run(decider)
    assert "slides.add" in events.kinds()
    assert [(t["verb"], t["why"]) for t in told if t["what"] == "step.failed"] == [("slides", why)]


def test_a_say_that_is_only_steps_does_them_after_what_was_said() -> None:
    parser = StepParser(strict=False)
    lines = ("say: That is demand.", "say: [slide: 2] [point: slide.supply]", "note n: seen")
    steps = [step for line in lines if (step := parser.feed(line))]
    said, alone = utterances_from_steps(steps, "seg")
    assert said.text == "That is demand." and not said.board and not said.cues
    assert not alone.text and [s.verb for s in alone.board] == ["slide", "point", "note"]
    with pytest.raises(StepError, match="say takes words"):  # a script's author is told
        parse_steps("say: [slide: 2]")


async def test_a_voice_that_streams_word_timings_gives_them_to_the_clip() -> None:
    """The way a voice such as Cartesia's or ElevenLabs' gives the time of each word:
    only on its streaming path, through LiveKit's own emitter."""
    from types import SimpleNamespace

    from livekit.agents import APIConnectOptions, tts
    from livekit.agents.types import TimedString

    from lecturer.speech.voice import Voice

    rate, words = 16000, ["Here", "is", "the", "full", "table."]

    class Stream(tts.SynthesizeStream):
        async def _run(self, emitter: tts.AudioEmitter) -> None:
            emitter.initialize(
                request_id="r", sample_rate=rate, num_channels=1, mime_type="audio/pcm", stream=True
            )
            emitter.start_segment(segment_id="s")
            async for _ in self._input_ch:
                pass
            for n, word in enumerate(words):
                emitter.push_timed_transcript(TimedString(f"{word} ", start_time=n * 0.25))
                emitter.push(b"\0\0" * (rate // 4))  # a quarter of a second
            emitter.end_segment()

    class TimedVoice(tts.TTS):
        def __init__(self) -> None:
            caps = tts.TTSCapabilities(streaming=True, aligned_transcript=True)
            super().__init__(capabilities=caps, sample_rate=rate, num_channels=1)

        def synthesize(self, text: str, *, conn_options: Any = None) -> Any:
            raise AssertionError("a voice with word timings is streamed to")

        def stream(self, *, conn_options: Any = None) -> Stream:
            return Stream(tts=self, conn_options=conn_options or APIConnectOptions())

    voice = SimpleNamespace(_tts=TimedVoice())
    voice._audio = Voice._audio.__get__(voice)
    clip = Clip(" ".join(words))
    await asyncio.wait_for(Voice._synthesize(voice, clip), 5)  # type: ignore[arg-type]
    assert clip.error is None and abs(clip.duration_ms - 1250) < 30
    assert clip.at_ms(clip.text.index("full")) == 750


def test_a_step_on_a_line_after_a_say_comes_after_the_steps_inside_its_words() -> None:
    steps = parse_steps("title: T\nsay: Good. [write a: x = 1] Now the rule.\nerase: a")
    (said,) = (u for u in utterances_from_steps(steps, "seg") if u.text)
    # Written in that order, done in that order: the line is not erased before it is there.
    assert not said.board
    assert [[s.verb for s in cue.steps] for cue in said.cues] == [["write", "erase"]]
