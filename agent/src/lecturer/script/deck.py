"""Slide decks: what lesson prep hands the lecturer to show.

A deck file sits beside the lesson scripts, as `<course>/<deck>.deck`.
Slides are a fixed 16:9 shape and are drawn in each browser, not sent as pictures.

    ---
    id: chain-rule
    title: The chain rule
    ---
    slide: Two jobs, one after the other
    > A composition is one function fed into another.
    - (inside) The inside job turns x into u.
    - (outside) The outside job turns u into y.
    $ (comp) y = f(g(x))
    image: chain-rule-machines.svg
    area work: 0.55 0.55 0.4 0.35

Lines in a slide:
    > text            a paragraph
    - text            a bullet
    $ LaTeX           an equation
    image: <file>     a picture, from the same folder as the deck, or, as
                      <folder>/<file>, from another course's
    video: <file | address>    a video: a file from that folder, or a YouTube or Twitch
                               address. The lecturer plays it with `play:`
    area <name>: x y w h    an empty area the lecturer can write in, as fractions
                            of the slide's width and height

    about: <text>   for the teacher only: what the slide is for, and how to use it well
    step: <text>    for the teacher only: what students see at this step

Steps. A slide can be shown a step at a time (`[step: 2]` inside a `say`). What comes
before the first `step:` is there from the start, and what comes after a `step:` line
appears at that step. Its place is kept from the start, so nothing else moves. (A
`step:` line before anything else says what is there from the start.)

    slide: How long is it in the coil?
    step: The question
    > The coil is 5 cm long. The slug moves at 10 m/s.
    step: The sum
    $ 0.05 / 10 = 0.005 \\text{ s}

A designed slide is an HTML file instead of lines, and its `step:` lines say, in order,
what each of its steps shows (`lessons/README.md` says how to write the file):

    slide: The pull
    about: Ask what happens next at step 2, before going on. Step 3 is the answer.
    html: pull.html
    step: The slug outside the coil
    step: The slug stopped at the centre
    step: The slug past the centre, being pulled back

What `about:` and `step:` lines say is never sent to browsers: it can give away answers.

Parts of a designed slide. Anything in its file with `data-part="<name>"` is a part.
The lecturer can mark a part (`mark: box slide.<name>`), and write or draw beside it
(`note @<name>: ...`). Its names are sent to browsers; what a `part:` line says about
it is for the teacher only:

    part: pull-arrow: the green arrow; its length is not to scale

Sounds. A slide can play a sound file from the lesson folder when the class reaches
one of its steps going forward (step 1: when the slide is first shown):

    sound: 3 bells.mp3

`(name)` after the marker names an item so the lecturer can mark it later with
`mark: highlight slide.name`. Areas can be marked by name too.
"""

from __future__ import annotations

import re
from functools import lru_cache
from html.parser import HTMLParser
from typing import Any

from .lesson import lesson_file
from .media import picture_file, slide_file, sound_file, video_ref

_NAME = re.compile(r"^\((?P<name>[A-Za-z][\w-]*)\)\s*(?P<rest>.*)$")
_AREA = re.compile(r"^area\s+(?P<name>[A-Za-z][\w-]*)\s*:\s*(?P<box>.+)$")
_PART_LINE = re.compile(r"^part:\s*(?P<name>[A-Za-z][\w-]*)\s*:\s*(?P<text>.+)$")
_SOUND_LINE = re.compile(r"^sound:\s*(?:(?P<step>\d+)\s+)?(?P<file>\S+)$")
# Names a lecturer writes to that are not parts: the slide's body, and the board's.
RESERVED = ("slide", "board")
KINDS = {">": "text", "-": "bullet", "$": "math"}
MOST_STEPS = 40  # in one slide. The web app's slide frame has the same limit
START = "What is there from the start"


class DeckError(ValueError):
    pass


def parse_deck(text: str, folder: str) -> dict[str, Any]:
    """Parse a deck, as browsers are sent it. `folder` is its folder under lessons/,
    used for picture paths."""
    return read_deck(text, folder)[0]


def read_deck(text: str, folder: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A deck as browsers are sent it, and what only the teacher is told: for each
    slide, what it is `about`, and what students see at each of its `steps`."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise DeckError("a deck starts with a --- header")
    try:
        end = next(i for i, ln in enumerate(lines[1:], 1) if ln.strip() == "---")
    except StopIteration:
        raise DeckError("the deck header is not closed with ---") from None
    head = {}
    for ln in lines[1:end]:
        if ln.strip():
            key, _, value = ln.partition(":")
            head[key.strip()] = value.strip()
    if not head.get("id"):
        raise DeckError("the deck header needs an id")

    slides: list[dict[str, Any]] = []
    guide: list[dict[str, Any]] = []
    for number, raw in enumerate(lines[end + 1 :], end + 2):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue

        def fail(msg: str, number: int = number) -> DeckError:
            return DeckError(f"line {number}: {msg}")

        if line.startswith("slide:"):
            slides.append({"title": line[6:].strip(), "items": [], "areas": {}})
            guide.append({"about": "", "steps": [], "parts": {}})
            continue
        if not slides:
            raise fail("content before the first `slide:`")
        slide, told = slides[-1], guide[-1]
        before = len(slide["items"])
        if line.startswith("about:"):
            told["about"] = f"{told['about']} {line[6:].strip()}".strip()
            continue
        if line.startswith("step:"):
            if not line[5:].strip():
                raise fail("step takes what students see at that step")
            if not told["steps"] and slide["items"]:
                told["steps"].append(START)
            told["steps"].append(line[5:].strip())
            if len(told["steps"]) > MOST_STEPS:
                raise fail(f"a slide can have {MOST_STEPS} steps at most")
            continue
        if line.startswith("html:"):
            designed = slide_file(line[5:], folder)
            if designed is None:
                raise fail("html takes a file such as pull.html, in plain letters")
            if slide["items"] or "html" in slide:
                raise fail("a designed slide is one html file, with no other lines")
            slide["html"] = designed
            parts = slide_parts(designed)
            if parts:
                slide["parts"] = parts
            continue
        if m := _PART_LINE.match(line):
            if "html" not in slide:
                raise fail("part: is for a designed slide, after its html: line")
            if m["name"] not in slide.get("parts", []):
                raise fail(f'the slide has no part called {m["name"]!r} (data-part="...")')
            told["parts"][m["name"]] = m["text"].strip()
            continue
        if line.startswith("sound:"):
            m = _SOUND_LINE.match(line)
            heard = sound_file(m["file"], folder) if m else None
            if m is None or heard is None:
                raise fail("sound takes [a step] and a sound file: `sound: 3 bells.mp3`")
            slide.setdefault("sounds", {})[str(int(m["step"] or "1"))] = heard
            continue
        if m := _AREA.match(line):
            try:
                box = [float(v) for v in m["box"].split()]
            except ValueError:
                raise fail("an area is four numbers: x y w h") from None
            if len(box) != 4 or not all(0 <= v <= 1 for v in box):
                raise fail("an area is four numbers between 0 and 1: x y w h")
            if box[0] + box[2] > 1.001 or box[1] + box[3] > 1.001:
                raise fail("the area goes off the slide")
            slide["areas"][m["name"]] = box
        elif line.startswith("image:"):
            picture = picture_file(line[6:], folder)
            if picture is None:
                raise fail("image takes a picture file, such as cell.jpg, in plain letters")
            slide["items"].append({"kind": "image", "name": "", "content": picture})
        elif line.startswith("video:"):
            ref = video_ref(line[6:].strip(), folder)
            if ref is None:
                raise fail("video takes a video file, or a YouTube or Twitch address")
            slide["items"].append(
                {"kind": "video", "name": "", "content": ref.id, "video": ref.to_json()}
            )
        elif line[0] in KINDS and line[1:2] in ("", " "):
            body = line[1:].strip()
            name = ""
            if m := _NAME.match(body):
                name, body = m["name"], m["rest"]
            if not body:
                raise fail("this line has no content")
            slide["items"].append({"kind": KINDS[line[0]], "name": name, "content": body})
        else:
            raise fail(f"not a slide line: {line!r}")
        if len(slide["items"]) > before:
            if "html" in slide:
                raise fail("a designed slide is one html file, with no other lines")
            if len(told["steps"]) > 1:
                slide["items"][-1]["step"] = len(told["steps"])
    if not slides:
        raise DeckError("the deck has no slides")
    for number, (slide, told) in enumerate(zip(slides, guide, strict=True), 1):
        if len(told["steps"]) > 1:
            slide["steps"] = len(told["steps"])
        for at in slide.get("sounds", {}):
            if not 1 <= int(at) <= slide.get("steps", 1):
                raise DeckError(f"slide {number}: a sound at step {at}, which it does not have")
    return {"id": head["id"], "title": head.get("title", ""), "slides": slides}, guide


class _PartReader(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.names: dict[str, None] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for key, name in attrs:
            if key == "data-part" and name and re.fullmatch(r"[A-Za-z][\w-]*", name, re.ASCII):
                if name not in RESERVED:
                    self.names[name] = None
                return


def slide_parts(file: str) -> list[str]:
    """The names of the parts of a designed slide, in the order its file has them.
    None can be known if the file cannot be read."""
    try:
        text = lesson_file(file).read_text(encoding="utf-8-sig")
    except OSError:
        return []
    reader = _PartReader()
    reader.feed(text)
    reader.close()
    return list(reader.names)


def numbered(text: str) -> str:
    """A deck as it is written, with its slides and steps numbered, for the teacher to
    read: `slide 5: Who was Mozi?`, `step 2: The answer above the question`. The
    teacher goes to slides and steps by number, and should not have to count lines to
    find one."""
    out, slide, step, shown = [], 0, 0, False
    for line in text.splitlines():
        bare = line.strip()
        if bare.startswith("slide:"):
            slide, step, shown = slide + 1, 0, False
            line = f"slide {slide}:{bare[6:]}"
        elif bare.startswith("step:"):
            if step == 0 and shown:
                # What comes before the first step is its step 1, as `read_deck` has it.
                out.append(f"step 1: {START}")
                step = 1
            step += 1
            line = f"step {step}:{bare[5:]}"
        elif step == 0 and (bare[:1] in KINDS or bare.startswith(("image:", "video:"))):
            shown = True
        out.append(line)
    return "\n".join(out)


@lru_cache(maxsize=32)
def _load(name: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    # utf-8-sig: without the mark some editors put first in a file.
    text = lesson_file(f"{name}.deck").read_text(encoding="utf-8-sig")
    deck, guide = read_deck(text, name.split("/")[0])
    return {**deck, "name": name}, guide


def load_deck(name: str) -> dict[str, Any]:
    """Load the deck `<name>.deck`, where the name is `<course>/<deck>`."""
    return _load(name)[0]


def slide_guide(deck: dict[str, Any], n: int) -> dict[str, Any]:
    """What only the teacher is told about slide `n` of a deck that has been loaded.
    A slide made during the class has nothing more to tell."""
    nothing: dict[str, Any] = {"about": "", "steps": [], "parts": {}}
    try:
        guide = _load(deck["name"])[1] if deck.get("name") else []
    except (OSError, ValueError):  # the file has gone, or has been changed, since
        return nothing
    return guide[n - 1] if 1 <= n <= len(guide) else nothing


if __name__ == "__main__":
    # Prints a deck as the browser receives it:
    # `python -m lecturer.script.deck <course>/<deck>`.
    import json
    import sys

    if len(sys.argv) != 2 or not re.fullmatch(r"[a-z0-9-]+/[a-z0-9-]+", sys.argv[1]):
        sys.exit("usage: python -m lecturer.script.deck <course>/<deck>")
    print(json.dumps(load_deck(sys.argv[1])))
