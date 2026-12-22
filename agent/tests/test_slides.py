"""Slides with steps, and slides designed as a whole."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lecturer.check import check, designed_slide
from lecturer.room.stage import Stage, stage_events
from lecturer.script import deck as decks
from lecturer.script.deck import DeckError, load_deck, parse_deck, read_deck, slide_guide
from lecturer.script.lesson import load_prep
from lecturer.script.steps import StepError, StepParser

HEAD = "---\nid: d\ntitle: D\n---\n"
SECRET = "the answer is forty"


@pytest.fixture
def lessons(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CH_LESSONS_DIR", str(tmp_path))
    (tmp_path / "c").mkdir()
    decks._load.cache_clear()
    yield tmp_path / "c"
    decks._load.cache_clear()


def run(stage: Stage, *lines: str) -> None:
    parser = StepParser()
    for line in lines:
        step = parser.feed(line)
        assert step is not None
        for ev in stage_events(step, stage):
            stage.apply(ev)


def test_lines_after_a_step_appear_at_it() -> None:
    deck, guide = read_deck(HEAD + "slide: S\n> one\nstep: two comes\n> two\n- three\n", "c")
    assert [item.get("step", 1) for item in deck["slides"][0]["items"]] == [1, 2, 2]
    assert deck["slides"][0]["steps"] == 2
    assert guide[0]["steps"] == [decks.START, "two comes"]
    # A step said before anything else is what is there from the start.
    deck, guide = read_deck(HEAD + "slide: S\nstep: first\n> one\nstep: second\n> two\n", "c")
    assert [item.get("step", 1) for item in deck["slides"][0]["items"]] == [1, 2]
    assert guide[0]["steps"] == ["first", "second"]


def test_what_is_for_the_teacher_is_not_sent_to_browsers(lessons: Path) -> None:
    text = f"slide: S\nabout: {SECRET}\nhtml: s.html\nstep: a question\nstep: {SECRET}\n"
    (lessons / "d.deck").write_text(HEAD + text)
    deck = load_deck("c/d")
    stage = Stage()
    stage.apply({"type": "slides.load", "deck": deck})
    assert SECRET not in json.dumps(deck) + json.dumps(stage.snapshot())
    assert deck["slides"][0]["html"] == "c/s.html"
    assert slide_guide(deck, 1) == {
        "about": SECRET,
        "steps": ["a question", SECRET],
        "parts": {},
    }
    assert slide_guide(deck, 9)["steps"] == []


@pytest.mark.parametrize(
    "body",
    [
        "slide: S\n> words\nhtml: s.html\n",
        "slide: S\nhtml: s.html\n> words\n",
        "slide: S\nhtml: ../s.html\n",
        "slide: S\nhtml: s.svg\n",
        "slide: S\nstep:\n",
        "slide: S\n" + "step: one more\n" * 41,
    ],
)
def test_slides_that_do_not_read(body: str) -> None:
    with pytest.raises(DeckError):
        parse_deck(HEAD + body, "c")


def test_steps_go_on_back_and_to_a_number_and_each_slide_keeps_its_own() -> None:
    deck = parse_deck(
        HEAD + "slide: A\nhtml: a.html\nstep: 1\nstep: 2\nstep: 3\nslide: B\n> b\n", "c"
    )
    stage = Stage()
    stage.apply({"type": "slides.load", "deck": deck})
    assert stage.seen == {}  # loaded, and not yet on the stage
    run(stage, "show: slides | board", "step: next", "step: next")
    # Past the last step is an error that says so, like a slide that is not there.
    with pytest.raises(ValueError, match="slide 1 is at step 3 of 3, so there is no step next"):
        run(stage, "step: next")
    assert stage.step_at(1) == 3 and stage.seen == {1: 3}
    run(stage, "step: back")
    assert stage.step_at(1) == 2 and stage.seen == {1: 3}
    run(stage, "step: replay", "slide: 2")
    with pytest.raises(ValueError, match="no step next"):
        run(stage, "step: next")
    assert stage.steps[1] == {"at": 2, "plays": 1}
    assert stage.step_at(2) == 1 and stage.seen == {1: 3, 2: 1}
    run(stage, "slide: 1", "step: 1", "step: replay")
    with pytest.raises(ValueError, match="at step 1 of 3, so there is no step back"):
        run(stage, "step: back")
    assert stage.steps[1] == {"at": 1, "plays": 1}
    again = Stage.from_snapshot(json.loads(json.dumps(stage.snapshot())))
    assert again.steps == stage.steps and again.seen == stage.seen


def test_a_designed_slide_is_written_on_in_its_areas_beside_its_parts_and_in_a_note(
    lessons: Path,
) -> None:
    (lessons / "a.html").write_text("<svg><g data-part=\"slug\"></g><g data-part='coil'></g></svg>")
    deck = parse_deck(HEAD + "slide: A\nhtml: a.html\narea work: 0.5 0.5 0.4 0.4\n", "c")
    assert deck["slides"][0]["parts"] == ["slug", "coil"]
    stage = Stage()
    stage.apply({"type": "slides.load", "deck": deck})
    run(stage, "note a @work: here", "note b @slug: beside it", "note c @slide: in the corner")
    with pytest.raises(ValueError, match=r"no part called 'iron'.*slug, coil"):
        run(stage, "note d @iron: nowhere")
    assert [line["id"] for line in stage.ink[1]] == ["a", "b", "c"]


def test_the_teacher_points_at_a_part_and_puts_the_pointer_away() -> None:
    stage = Stage()
    stage.apply({"type": "slides.load", "deck": parse_deck(HEAD + "slide: A\n> (x) one\n", "c")})
    run(stage, "point: slide.x")
    assert stage.pointer == {1: "x"}
    stage.apply({"type": "slides.point", "name": ""})
    assert stage.pointer == {}
    assert Stage.from_snapshot(stage.snapshot()).pointer == {}


def test_part_lines_are_for_the_teacher_and_name_real_parts(lessons: Path) -> None:
    (lessons / "a.html").write_text(
        '<style>[data-part="other"] {color:blue}</style><p data-part=claim>x</p>'
    )
    deck, guide = read_deck(HEAD + "slide: A\nhtml: a.html\npart: claim: the main claim\n", "c")
    assert guide[0]["parts"] == {"claim": "the main claim"}
    assert "main claim" not in json.dumps(deck)
    with pytest.raises(DeckError, match="no part called 'other'"):
        read_deck(HEAD + "slide: A\nhtml: a.html\npart: other: no\n", "c")
    with pytest.raises(DeckError, match="designed slide"):
        read_deck(HEAD + "slide: A\n> text\npart: claim: no\n", "c")


def test_a_step_plays_its_sound_going_forward_only() -> None:
    text = HEAD + "slide: A\nstep: one\n> a\nstep: two\n> b\nsound: 2 bell.mp3\n"
    text += "slide: B\n> c\nsound: gong.ogg\n"
    deck = parse_deck(text, "c")
    assert deck["slides"][0]["sounds"] == {"2": "c/bell.mp3"}
    stage = Stage()
    stage.apply({"type": "slides.load", "deck": deck})
    stage.apply({"type": "stage.show", "rows": [[{"source": "slides"}]]})
    played = []
    parser = StepParser()
    for line in (
        "step: next",
        "step: back",
        "step: 2",
        "step: replay",
        "slide: next",
        "slide: back",
        "slide: next",
        "sound: c/other.wav",
        "sound: off",
    ):
        for ev in stage_events(parser.feed(line), stage):
            stage.apply(ev)
            if ev["type"].startswith("sound."):
                played.append(ev.get("src", "off"))
    # Forward to 2, again forward to 2, the replay of 2, slide B shown for the first
    # time; not going back, and not B a second time.
    assert played == ["c/bell.mp3", "c/bell.mp3", "c/bell.mp3", "c/gong.ogg", "c/other.wav", "off"]
    assert stage.sound["src"] is None
    with pytest.raises(DeckError, match="step 3"):
        parse_deck(HEAD + "slide: A\n> a\nsound: 3 bell.mp3\n", "c")
    with pytest.raises(StepError):
        StepParser().feed("sound: https://example.com/a.mp3")


def test_a_lesson_with_no_script_has_the_slides_its_header_names(lessons: Path) -> None:
    (lessons / "l.notes.md").write_text(
        "---\nid: l\ncourse: c\ntitle: L\nslides: c/d\n---\nTeach it.\n"
    )
    (lessons / "d.deck").write_text(HEAD + "slide: The first\n> words\n")
    prep = load_prep("c/l")
    assert prep.deck_name == "c/d" and "The first" in prep.deck
    assert ("ok", "the slides c/d.deck read: 1 slides") in check("c/l")
    (lessons / "d.deck").unlink()
    assert any(kind == "problem" and "no c/d.deck" in text for kind, text in check("c/l"))


def test_the_checker_finds_what_a_designed_slide_cannot_do(lessons: Path) -> None:
    def found(html: str, steps: int = 2) -> str:
        (lessons / "s.html").write_text(html)
        return " ".join(text for _, text in designed_slide("c/s.html", steps))

    assert found('<p data-from="2">Two</p><svg xmlns="http://www.w3.org/2000/svg"></svg>') == ""
    assert "step 3" in found("<style>.from-3 p { color: red }</style>")
    assert "scripts" in found("<script>1</script>")
    assert "scripts" in found('<p onclick="1">One</p>')
    assert "web" in found('<img src="https://example.com/a.png">')
    assert "not there" in " ".join(text for _, text in designed_slide("c/none.html", 1))


def test_opening_sound_only_plays_when_visible(lessons: Path) -> None:
    (lessons / "d.deck").write_text(
        HEAD + "slide: A\n> a\nsound: a.wav\nslide: B\n> b\nsound: b.wav\n"
        "step: more\n> more\nsound: 2 more.wav\n"
    )
    stage = Stage()
    run(stage, "slides: c/d", "slide: 2", "step: next", "step: back")
    assert stage.sound == {"src": None, "plays": 0}
    run(stage, "show: slides 1 | board")
    assert stage.sound == {"src": "c/a.wav", "plays": 1}
    run(stage, "show: slides", "show: board", "show: slides")
    assert stage.sound == {"src": "c/b.wav", "plays": 2}
    run(stage, "slides: c/d")
    assert stage.sound == {"src": "c/a.wav", "plays": 3}


def test_picture_cache_tracks_local_assets_and_slide_positions(lessons: Path) -> None:
    from lecturer.script.slide_pictures import _prepare

    html = '<img src="/lesson-files/c/diagram.svg">'
    (lessons / "s.html").write_text(html)
    (lessons / "d.deck").write_text(HEAD + "slide: Diagram\nhtml: s.html\n")
    image = lessons / "diagram.svg"
    image.write_text('<svg xmlns="http://www.w3.org/2000/svg"><title>Before</title></svg>')
    original, pages = _prepare("c/d")
    assert "data:image/svg+xml;base64," in pages[0][2]
    image.write_text('<svg xmlns="http://www.w3.org/2000/svg"><title>After</title></svg>')
    changed, _ = _prepare("c/d")
    assert changed != original
    (lessons / "d.deck").write_text(HEAD + "slide: Intro\n> Begin\nslide: Diagram\nhtml: s.html\n")
    decks._load.cache_clear()
    moved, pages = _prepare("c/d")
    assert moved != changed and pages[0][0] == 2


def test_prepared_video_is_only_playable_once_revealed() -> None:
    deck = parse_deck(
        HEAD + "slide: Watch\n> Predict first\nstep: film\nvideo: recording.mp4\n", "c"
    )
    stage = Stage()
    stage.apply({"type": "slides.load", "deck": deck})
    run(stage, "show: slides")
    assert stage.video_in_view() is None
    run(stage, "step: next")
    assert stage.video_in_view()["id"] == "c/recording.mp4"


def test_a_slide_is_reached_by_number_by_place_and_by_title() -> None:
    stage = Stage()
    slides = [
        {"title": "The Warring States", "items": [], "areas": {}, "steps": 3},
        {"title": "The Warring States, year by year", "items": [], "areas": {}},
        {"title": "Standards", "items": [], "areas": {}, "steps": 4},
    ]
    stage.apply({"type": "slides.load", "deck": {"id": "d", "title": "D", "slides": slides}})
    stage.apply({"type": "stage.show", "rows": [[{"source": "slides"}]]})
    run(stage, "slide: 3.2")
    assert (stage.slide, stage.step_at(3)) == (3, 2)
    run(stage, "slide: The Warring States")  # the slide of exactly that title
    assert stage.slide == 1
    run(stage, "slide: standards")
    assert (stage.slide, stage.step_at(3)) == (3, 2)  # at the step it was left on
    run(stage, "slide: year by year")  # the only one with those words in its title
    assert stage.slide == 2
    # What is not there is not guessed at: the nearest slide could be the wrong one.
    for line, why in [
        ("slide: 9", "the deck has 3"),
        ("slide: 3.7", "slide 3 has 4 steps"),
        ("slide: Warring", "2 slides have a title like"),
        ("slide: Mencius", "no slide has a title like"),
        ("slide: back", "no slide back from slide 1"),
    ]:
        stage.apply({"type": "slides.go", "n": 1})
        with pytest.raises(ValueError, match=why):
            run(stage, line)
    stage.apply({"type": "slides.go", "n": 3})
    with pytest.raises(ValueError, match="no step 9"):
        run(stage, "step: 9")


def test_a_deck_is_numbered_for_the_teacher_to_read() -> None:
    text = "slide: A\nabout: x\nstep: one\nstep: two\n\nslide: B\n> text"
    assert decks.numbered(text) == (
        "slide 1: A\nabout: x\nstep 1: one\nstep 2: two\n\nslide 2: B\n> text"
    )


def test_pointing_at_what_a_slide_does_not_have_is_an_error_and_not_passed_over() -> None:
    stage = Stage()
    slides = [{"title": "Map", "items": [], "areas": {}, "html": "c/map.html", "parts": ["song"]}]
    stage.apply({"type": "slides.load", "deck": {"id": "d", "title": "D", "slides": slides}})
    run(stage, "point: slide.song")
    assert stage.pointer == {1: "song"}
    # Nothing would be drawn, and the teacher would go on as if it had been.
    with pytest.raises(ValueError, match=r"nothing called 'qin' to point at \(it has: song\)"):
        run(stage, "point: slide.qin")
    with pytest.raises(ValueError, match="nothing called 'qin' to mark"):
        run(stage, "mark: box slide.qin")
    run(stage, "mark: clear slide.qin")  # clearing what was never marked harms nothing


def test_numbered_steps_count_what_is_there_from_the_start_as_step_one() -> None:
    text = "slide: S\n> Price goes up.\nstep: The curve appears\n$ y = x\nstep: The answer\n> 42"
    deck, guide = read_deck(HEAD + text, "c")
    assert deck["slides"][0]["steps"] == 3 and guide[0]["steps"][1] == "The curve appears"
    assert "step 2: The curve appears" in decks.numbered(text)
    assert "step 3: The answer" in decks.numbered(text)
