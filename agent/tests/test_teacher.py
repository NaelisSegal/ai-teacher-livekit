"""The live teacher's loop, with a pretend writer, voice and room. No models are called."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from fakes import PretendRoom, PretendVoice, until

from lecturer.models.writer_planner import ModelError, Use
from lecturer.room.events import ClassEvents
from lecturer.script.lesson import Prep, parse_segment
from lecturer.speech.decider import VoiceDecider
from lecturer.teaching.teacher import CLOSING, MAX_SAYS, Teacher

SCRIPT = """---
id: test
course: test
title: A test lesson
minutes: 5
---
part: 1 | Start | must | 1
say: This is the script's first part.
part: 2 | End | must | 1
say: This is the script's second part.
"""


@pytest.mark.parametrize("bad", ["nan", "inf", "-inf", "-5", "1e400", "1e308", "601", "soon"])
def test_minutes_that_are_not_a_length_of_time_are_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="minutes"):
        parse_segment(SCRIPT.replace("minutes: 5", f"minutes: {bad}"))
    with pytest.raises(ValueError, match=r"line 7: .*minutes"):
        parse_segment(SCRIPT.replace("| must | 1\n", f"| must | {bad}\n", 1))


def test_a_lesson_need_not_say_its_minutes_but_a_part_must() -> None:
    for unset in ("minutes: 0\n", "minutes:\n", ""):
        assert parse_segment(SCRIPT.replace("minutes: 5\n", unset)).minutes == 0
    assert parse_segment(SCRIPT.replace("minutes: 5", "minutes: 7.5")).minutes == 7.5
    with pytest.raises(ValueError, match="minutes"):
        parse_segment(SCRIPT.replace("| must | 1\n", "| must | 0\n", 1))


class _Writer:
    """Gives each turn's lines from a list, and records what it was shown."""

    def __init__(self, turns: list[list[str] | Exception]) -> None:
        self.turns = turns
        self.shown: list[str] = []
        self.use = Use()

    async def lines(self, _system: str, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        self.shown.append(messages[-1]["content"])
        turn = self.turns.pop(0) if self.turns else ["end:"]
        if isinstance(turn, Exception):
            raise turn
        for line in turn:
            await asyncio.sleep(0)
            yield line


class _Decisions:
    """Every chat message is for the teacher, or (during a task) an answer."""

    def __init__(self) -> None:
        self.calls = 0

    async def ask_many(self, questions: list[str]) -> list[float | None]:
        self.calls += 1
        during_task = len(questions) == 3
        if len(questions) == 1:  # is the answer right?
            return [1.0]
        return [0.1, 0.0, 0.9] if during_task else [0.9, 0.0]


def make(
    turns: list[list[str] | Exception], names: dict[str, str] | None = None
) -> tuple[Teacher, _Writer, VoiceDecider]:
    events = ClassEvents(PretendRoom())  # type: ignore[arg-type]
    decider = VoiceDecider(PretendVoice(), events, gap_ms=0, pause_scale=0.1)  # type: ignore[arg-type]
    writer = _Writer(turns)
    teacher = Teacher(
        Prep(parse_segment(SCRIPT), SCRIPT, "", ""),
        decider,
        events,
        writer,  # type: ignore[arg-type]
        students=lambda: ["a", "b"],
        decisions=_Decisions(),
        time_scale=10,  # class time runs ten times faster, to match the voice
        name_of=names.get if names is not None else None,
    )
    return teacher, writer, decider


async def run(teacher: Teacher, decider: VoiceDecider, during: Any = None) -> None:
    voice = asyncio.create_task(decider.run())
    lesson = asyncio.create_task(teacher.run())
    if during:
        await during()
    await asyncio.wait_for(lesson, 10)
    voice.cancel()


async def test_a_pause_ends_the_turn_and_the_writer_sees_the_answers() -> None:
    teacher, writer, decider = make(
        [
            ["at: 1", "say: Write the partner of A T G.", "expect: TAC", "pause: 2 Try it"],
            ["say: Let's see.", "end:"],
        ]
    )

    async def during() -> None:
        await until(lambda: teacher._wait is not None)
        teacher.on_chat("a", "TAC")
        teacher.on_reaction("b", "done")

    await run(teacher, decider, during)
    assert len(writer.shown) == 2
    after = writer.shown[1]
    assert "The wait you set is over" in after
    assert 's1 "TAC" (right)' in after
    assert "1 of 2 pressed done" in after
    # Both students responded, so the wait ended early.
    assert "ended early" in after


async def test_a_message_for_the_teacher_takes_back_what_was_not_said() -> None:
    long = [f"say: Sentence number {n} of the lesson." for n in range(1, 30)]
    teacher, writer, decider = make([["at: 1", *long], ["say: To your question.", "end:"]])

    async def during() -> None:
        await until(lambda: "Sentence number 2 of the lesson." in teacher._said)
        teacher.on_chat("a", "what is a base?")

    await run(teacher, decider, during)
    respond = writer.shown[1]
    assert "Something has come in for you" in respond
    assert "taken back" in respond
    assert '"what is a base?" [for you]' in respond
    # Taken back means not said.
    assert "Sentence number 29 of the lesson." not in teacher._said


async def test_the_script_is_read_when_the_writer_fails() -> None:
    failure = ModelError("pretend failure")
    teacher, _writer, decider = make([failure, failure, ["end:"]])
    await run(teacher, decider)
    assert "This is the script's first part." in teacher._said


LONG = """---
id: long
course: test
title: A long test lesson
minutes: 5
---
part: 1 | Start | must | 1
title: Part one
{one}
pause: 1 Think about it
say: After the pause, still in part one.
part: 2 | Middle | must | 1
clear:
{two}
part: 3 | End | must | 1
{three}
"""


def _long(first: int, others: int) -> tuple[str, list[str]]:
    """A script with `first` sentences in its first part, before a pause, and `others`
    in each of the other two. And every sentence of it, in order."""

    def says(part: str, n: int) -> list[str]:
        return [f"Part {part}, sentence {k}." for k in range(1, n + 1)]

    one, two, three = says("one", first), says("two", others), says("three", others)
    script = LONG.format(
        one="\n".join(f"say: {t}" for t in one),
        two="\n".join(f"say: {t}" for t in two),
        three="\n".join(f"say: {t}" for t in three),
    )
    return script, [*one, "After the pause, still in part one.", *two, *three]


def _teaching(script: str, turns: list[list[str] | Exception], **more: Any) -> Any:
    events = ClassEvents(PretendRoom())  # type: ignore[arg-type]
    decider = VoiceDecider(PretendVoice(0.002), events, gap_ms=0, pause_scale=0.01)  # type: ignore[arg-type]
    writer = _Writer(turns)
    teacher = Teacher(
        Prep(parse_segment(script), script, "", ""),
        decider,
        events,
        writer,  # type: ignore[arg-type]
        students=lambda: ["a"],
        decisions=_Decisions(),
        time_scale=10,
        **more,
    )
    return teacher, writer, decider, events


class _CutOff(_Writer):
    """A writer that is cut off: each of these turns gives its lines and then fails.
    After them it ends the class."""

    def __init__(self, turns: list[list[str]]) -> None:
        super().__init__([])
        self.cut = turns

    async def lines(self, _system: str, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        if not self.cut:
            yield "end:"
            return
        for line in self.cut.pop(0):
            await asyncio.sleep(0)
            yield line
        raise ModelError("pretend failure")


async def test_a_part_read_from_the_script_is_read_to_its_end() -> None:
    """A writer's turn is cut off after `MAX_SAYS` sentences. A part of the script read
    because the writer failed is not a turn: it is read whole, its pause and what comes
    after the pause included. And the sentences of the turn that failed are not counted
    against it."""
    script, sentences = _long(MAX_SAYS + 4, 2)
    part_one = sentences[: MAX_SAYS + 5]
    teacher, _writer, decider, events = _teaching(script, [])
    # Twice the writer says a few sentences and fails. After the second, the script.
    said = [f"say: The writer's sentence number {k}." for k in range(1, MAX_SAYS)]
    teacher._writer = _CutOff([said[:4], said[4:]])  # type: ignore[assignment]
    await run(teacher, decider)
    assert [s for s in teacher._said if s in part_one] == part_one
    # The page the part began with, and the pause in the middle of it, were not lost.
    pages = events.board.pages.values()
    assert "Part one" in [ln.content for page in pages for ln in page if ln.kind == "title"]
    assert any(w.text == "Think about it" for w in teacher._record)


async def test_past_the_writer_limit_every_part_is_read_whole() -> None:
    """With no writer calls left the rest of the class is the script, a part at a time.
    Every sentence of every part is heard, then the class ends as the script does: the
    count of sentences is a writer's turn's, and does not run on from part to part."""
    script, sentences = _long(5, 5)
    teacher, writer, decider, _events = _teaching(script, [], writer_calls=0)
    await run(teacher, decider)
    assert len(sentences) > MAX_SAYS
    assert [s for s in teacher._said if s in sentences] == sentences
    assert CLOSING in teacher._said
    assert writer.shown == []  # the writer was never asked


async def test_a_new_wait_is_not_ended_by_answers_to_the_last_one() -> None:
    """Everyone answered the first task. The wait set straight after it (a second task,
    or time to watch a video) must run, not end at once because "everyone has responded"."""
    teacher, _writer, decider = make(
        [
            ["at: 1", "say: Try this.", "expect: 4", "pause: 30 What is 2 + 2?"],
            ["say: Good. Now a second one.", "pause: 6 What is 3 + 3?"],
            ["say: That is all.", "end:"],
        ]
    )

    async def during() -> None:
        await until(lambda: teacher._wait is not None)
        teacher.on_chat("a", "4")
        teacher.on_reaction("b", "done")

    await run(teacher, decider, during)
    first, second = teacher._record
    assert first.early and not second.early
    assert second.waited >= 5
    # What they had typed is still shown with the second wait, as more time would want.
    assert "a" in second.answers and not second.since


async def test_a_class_record_is_written_as_it_happens(tmp_path: Any) -> None:
    events = ClassEvents(PretendRoom())  # type: ignore[arg-type]
    decider = VoiceDecider(PretendVoice(), events, gap_ms=0, pause_scale=0.1)  # type: ignore[arg-type]
    writer = _Writer([["at: 1", "say: Try it.", "pause: 2 What is 2 + 2?"], ["end:"]])
    record = tmp_path / "recorded" / "room.jsonl"
    teacher = Teacher(
        Prep(parse_segment(SCRIPT), SCRIPT, "", ""),
        decider,
        events,
        writer,  # type: ignore[arg-type]
        students=lambda: ["a"],
        decisions=_Decisions(),
        time_scale=10,
        record=record,
    )

    async def during() -> None:
        await until(lambda: teacher._wait is not None)
        teacher.on_chat("a", "4")

    await run(teacher, decider, during)
    kinds = [json.loads(line)["kind"] for line in record.read_text(encoding="utf-8").splitlines()]
    assert "chat" in kinds and "wrote" in kinds
    assert any(
        json.loads(ln).get("text") == "4" for ln in record.read_text(encoding="utf-8").splitlines()
    )


async def test_an_answer_just_after_a_wait_is_still_an_answer() -> None:
    teacher, _writer, decider = make(
        [
            ["at: 1", "say: Try it.", "expect: 4", "pause: 2 What is 2 + 2?"],
            ["say: The answer is four, and here is why. " * 3, "say: And more.", "end:"],
        ]
    )

    async def during() -> None:
        await until(lambda: bool(teacher._record))  # the wait is over
        teacher.on_chat("a", "4")

    await run(teacher, decider, during)
    assert any("a typed" not in t and 's1 answered "4" (right)' in t for t in teacher._transcript)


class _NotYet(_Decisions):
    """Every typed answer is still on the way: none has reached the right answer."""

    async def ask_many(self, questions: list[str]) -> list[float | None]:
        if len(questions) == 1:
            return [0.0]
        return await super().ask_many(questions)


async def test_working_typed_in_the_chat_does_not_end_the_thinking_time() -> None:
    teacher, writer, decider = make(
        [
            ["at: 1", "say: Try it.", "expect: 16", "pause: 5 How many fit?"],
            ["say: Let's see.", "end:"],
        ]
    )
    teacher._decisions = _NotYet()

    async def during() -> None:
        await until(lambda: teacher._wait is not None)
        teacher.on_chat("a", "first I found the area, 12")
        teacher.on_chat("b", "the length is 3, then?")

    await run(teacher, decider, during)
    (wait,) = teacher._record
    assert not wait.early and wait.waited >= 4
    assert "not the right answer, yet" in writer.shown[1]


async def test_a_student_label_is_never_said_aloud() -> None:
    teacher, _writer, decider = make([["at: 1", "say: And s2, your setup was right.", "end:"]])
    await run(teacher, decider)
    assert "And one of you, your setup was right." in teacher._said


async def test_what_is_said_aloud_reaches_the_teacher_as_said() -> None:
    long = [f"say: Sentence number {n} of the lesson." for n in range(1, 30)]
    teacher, writer, decider = make([["at: 1", *long], ["say: To your question.", "end:"]])

    async def during() -> None:
        await until(lambda: "Sentence number 2 of the lesson." in teacher._said)
        teacher.on_speech("a", "why is it a third?")

    await run(teacher, decider, during)
    assert any('said aloud: "why is it a third?"' in shown for shown in writer.shown)


async def test_a_turn_with_nothing_heard_is_followed_up() -> None:
    long = [f"say: Sentence number {n} of the lesson." for n in range(1, 30)]
    teacher, writer, decider = make(
        [["at: 1", *long], ["say: Do you still have a question?", "end:"]]
    )

    async def during() -> None:
        await until(lambda: "Sentence number 2 of the lesson." in teacher._said)
        teacher.on_floor_turn("a", spoke=False, can_hear=True)

    await run(teacher, decider, during)
    assert any("nothing was heard" in shown and "still have a" in shown for shown in writer.shown)


def test_your_own_prompts_are_used_instead_of_ours(tmp_path: Any, monkeypatch: Any) -> None:
    from lecturer.teaching.teacher import prompt

    (tmp_path / "writer.md").write_text("Teach like this.", encoding="utf-8")
    monkeypatch.setenv("CH_PROMPTS_DIR", str(tmp_path))
    assert prompt("writer.md") == "Teach like this."
    assert "You plan the rest of a live class" in prompt("planner.md")  # not in the folder


async def test_past_the_writer_limit_the_script_is_read() -> None:
    events = ClassEvents(PretendRoom())  # type: ignore[arg-type]
    decider = VoiceDecider(PretendVoice(), events, gap_ms=0, pause_scale=0.1)  # type: ignore[arg-type]
    writer = _Writer([["at: 1", "say: Written by the writer."]])
    teacher = Teacher(
        Prep(parse_segment(SCRIPT), SCRIPT, "", ""),
        decider,
        events,
        writer,  # type: ignore[arg-type]
        students=lambda: ["a"],
        decisions=_Decisions(),
        time_scale=10,
        writer_calls=1,
    )
    writer.use.calls = 0

    async def counted(system: str, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        writer.use.calls += 1
        async for line in _Writer.lines(writer, system, messages):
            yield line

    writer.lines = counted  # type: ignore[method-assign]
    await run(teacher, decider)
    assert "Written by the writer." in teacher._said
    assert "This is the script's second part." in teacher._said
    assert writer.use.calls == 1


async def test_only_pages_from_the_prep_or_the_chat_can_be_opened() -> None:
    teacher, writer, decider = make(
        [["at: 1", "say: Look at this.", "open: https://somewhere.example/page"], ["end:"]]
    )
    await run(teacher, decider)
    assert any(e["kind"] == "bad line" for e in teacher.trace)
    assert "was not opened" in writer.shown[-1]


async def test_with_names_on_the_writer_knows_students_by_name_and_label() -> None:
    long = [f"say: Sentence number {n} of the lesson." for n in range(1, 30)]
    teacher, writer, decider = make(
        [["at: 1", *long], ["say: Good question, Ada.", "end:"]], names={"a": "Ada"}
    )

    async def during() -> None:
        await until(lambda: "Sentence number 2 of the lesson." in teacher._said)
        teacher.on_chat("a", "why is it a third?")

    await run(teacher, decider, during)
    assert any("Ada (s1)" in shown and "why is it a third?" in shown for shown in writer.shown)
    assert "may use their names" in teacher._system
    assert "Good question, Ada." in teacher._said


async def test_with_labels_only_nobody_is_named() -> None:
    teacher, _writer, decider = make([["at: 1", "say: Hello.", "end:"]])
    await run(teacher, decider)
    assert "nobody is named in class" in teacher._system
    assert teacher._handle("a") == "s1"


class _Pictures:
    """Pictures of the test deck's designed slide, as `slide_pictures.make` keeps them."""

    def seen(self, n: int, at: int) -> dict[str, Any] | None:
        words = ["There is a current in the coil.", f"step {at} words"]
        return {"words": words, "parts": {"slug": [0.2, 0.5, 0.1, 0.1]}} if n == 1 else None

    def picture(self, n: int, at: int) -> bytes | None:
        return f"png {n}-{at}".encode() if n == 1 else None


async def test_the_writer_sees_a_designed_slide_once_for_each_step(monkeypatch: Any) -> None:
    from pathlib import Path

    from lecturer.teaching import teacher as teaching

    lessons = Path(__file__).resolve().parents[2] / "dev" / "checks" / "lessons"
    monkeypatch.setenv("CH_LESSONS_DIR", str(lessons))
    monkeypatch.setenv("CH_WRITER_SEES", "on")
    monkeypatch.setattr(teaching.Teacher, "_pictures", lambda self: _Pictures())
    teacher, writer, decider = make(
        [
            ["at: 1", "slides: test/steps", "show: slides", "say: Here is the slide.", "pause: 1"],
            ["say: Still the same step.", "pause: 1"],
            ["step: next", "say: The next step.", "pause: 1"],
            ["say: The end.", "end:"],
        ]
    )
    await run(teacher, decider)
    pictures = [
        next((p for p in shown if isinstance(p, dict) and "image_url" in p), None)
        if isinstance(shown, list)
        else None
        for shown in writer.shown
    ]
    texts = [shown if isinstance(shown, str) else shown[-1]["text"] for shown in writer.shown]
    # Shown once for step 1, not again while it stays there, and once for step 2.
    assert [p is not None for p in pictures[:4]] == [False, True, False, True]
    assert "step 1 words" in texts[1] and "step 2 words" in texts[3]
    assert "slug (the iron slug, with the arrow under it)" in texts[1]
    assert "coil [not on it at this step]" in texts[1]
    # Each picture stays in the message it was shown with: taking one out would change
    # a message the model's service has already stored.
    assert sum(isinstance(msg["content"], list) for msg in teacher._messages) == 2


def test_old_pictures_leave_the_conversation_rarely_and_several_at_once(monkeypatch: Any) -> None:
    monkeypatch.setenv("CH_WRITER_PICTURES", "4")
    teacher, _, _ = make([])
    picture = {"type": "image_url", "image_url": {"url": "data:"}}
    for n in range(4):
        content = [{"type": "text", "text": f"Slide {n}:"}, picture, {"type": "text", "text": "up"}]
        teacher._messages += [
            {"role": "user", "content": content},
            {"role": "assistant", "content": "say: On we go."},
        ]
    assert teacher._forget_pictures(0) == []  # as many as may be kept: nothing is touched
    changed = teacher._forget_pictures(1)
    # One more would be too many, so the older ones go together, down to half.
    assert [msg["content"] for msg in teacher._messages[:6:2]] == ["up", "up", "up"]
    assert isinstance(teacher._messages[6]["content"], list)
    assert len(changed) == 3 and all(isinstance(was, list) for _, was in changed)


def test_one_picture_kept_is_only_the_newest(monkeypatch: Any) -> None:
    monkeypatch.setenv("CH_WRITER_PICTURES", "1")
    teacher, _, _ = make([])
    picture = {"type": "image_url", "image_url": {"url": "data:"}}
    content = [{"type": "text", "text": "Slide 1:"}, picture, {"type": "text", "text": "up"}]
    teacher._messages.append({"role": "user", "content": content})
    assert teacher._forget_pictures(0) == []  # the newest stays while nothing new comes
    assert len(teacher._forget_pictures(1)) == 1
    assert teacher._messages[0]["content"] == "up"


async def test_a_say_that_is_only_a_step_still_does_the_step() -> None:
    teacher, writer, decider = make(
        [
            ["at: 1", "say: Here is a line.", "write a: x = 1", "say: [mark: box a]", "pause: 1"],
            ["say: On we go.", "end:"],
        ]
    )
    await run(teacher, decider)
    assert [line.marks for line in teacher._events.board.lines if line.id == "a"] == [{"": "box"}]
    assert "could not be read" not in str(writer.shown[1])


async def test_the_writer_is_told_when_a_step_inside_its_words_could_not_be_done() -> None:
    teacher, writer, decider = make(
        [
            ["at: 1", "say: Look at this [mark: box nothing] line.", "pause: 1"],
            ["say: On we go.", "end:"],
        ]
    )
    await run(teacher, decider)
    assert "Look at this line." in teacher._said  # the words were still said
    assert "Inside a `say` you wrote [mark: box nothing]" in writer.shown[1]


def test_writer_describes_fixed_panes_and_labels_both_pictures(monkeypatch: Any) -> None:
    teacher, _, _ = make([])
    stage = teacher._events.stage
    slides = [
        {"title": name, "items": [], "areas": {}, "html": name + ".html"}
        for name in ("A", "B", "C")
    ]
    stage.apply({"type": "slides.load", "deck": {"id": "test", "slides": slides}})
    stage.apply(
        {
            "type": "stage.show",
            "rows": [[{"source": "slides", "slide": 2}, {"source": "slides", "slide": 3}]],
        }
    )

    class Pictures:
        def seen(self, n: int, at: int) -> None:
            return None

        def picture(self, n: int, at: int) -> bytes:
            return str(n).encode()

    monkeypatch.setattr(teacher, "_pictures", Pictures)
    assert teacher._new_pictures() == [(2, 1, b"2"), (3, 1, b"3")]
    assert teacher._new_pictures() == []
    text = teacher._stage_text()
    assert "loaded but not on the stage: slide 1" in text
    assert "showing: slide 2" in text and "showing: slide 3" in text


async def test_the_model_that_sorts_messages_is_told_what_is_on_the_screen() -> None:
    teacher, _, _ = make([])
    stage = teacher._events.stage
    slides = [{"title": "Where the curves meet", "items": [], "areas": {}}]
    stage.apply({"type": "slides.load", "deck": {"id": "d", "title": "D", "slides": slides}})
    stage.apply({"type": "stage.show", "rows": [[{"source": "slides"}]]})
    asked: list[str] = []

    class Decisions:
        async def ask_many(self, questions: list[str]) -> list[float | None]:
            asked.extend(questions)
            return [0.9, 0.0]

    teacher._decisions = Decisions()  # type: ignore[assignment]
    teacher.on_chat("a", "why is the red line steeper?")
    await until(lambda: bool(asked))
    assert 'On the screen is a slide, "Where the curves meet"' in asked[0]
