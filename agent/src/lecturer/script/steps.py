"""The say / write / mark stream.

A lesson script and (later) the live writer both produce the same thing: lines of
steps, speaking and board actions mixed together.

    say: Let's call this function g.
    write g: g(x) = (\\part{inner}{3x + 1})^5
    say: The outside is "something to the fifth", and the inside is 3x plus 1.
    mark: highlight g.inner
    pause: 20 Try it yourself.

Verbs:
    say: <one or more sentences>
    write [id]: <LaTeX>            an equation line
    note [id]: <plain text>        a line of ordinary text
    title: <plain text>            wipes the board and starts a new page
    page: <an earlier title>       brings that page back (wiped pages are kept)
    mark: <style> [id[.part]]      styles: highlight, underline, box, dim, clear
    erase: <id>
    clear:
    gap:                           leaves a space before the next line, to set a new
                                   problem apart from the one above it
    column: right [beside <id>]    the next lines go in a second column, starting level
                                   with that line (or at the top) and going down from there
    column: left                   back to the first column
    pause: <seconds> [what the class should do]

The stage (what students look at) has more than the board:
    show: board                    what is on the stage: board, slides or screen,
    show: slides | board           or several side by side, left to right as written,
    show: slides | board / screen  with / starting a new row underneath
    show: slides 1 | slides 2      a pane can be fixed to one slide,
    show: board Rates multiply | board   or to one board page, by its title
    slides: <deck>                 loads a deck from lesson prep, as <course>/<deck>. (The
                                   deck a lesson names in its header needs no loading:
                                   the first `slide:` or `step:` loads it, and puts the
                                   slides on the stage if they are not there)
    slide: <number | next | back>  goes to that slide, at the step it was left on
    slide: <number>.<step>         goes to that slide at that step: `slide: 4.2`
    slide: <its title>             goes to the slide of that title (or the only one whose
                                   title has those words in it)
    step: <number | next | back>   the slide showing goes to that step, or on or back one
    step: replay                   shows the change to the step it is at once more
    slide: new <title>             makes a new, empty slide at the end of the deck and
                                   shows it (in a lesson with no deck, it is the first
                                   slide of a new one). For a question that deserves one
    write [id] @slide: <LaTeX>     adds to the slide's own body, under what is there.
    note [id] @slide: <text>       A note that begins with `- ` is a bullet. Pictures,
                                   graphs, tables and flowcharts can be added so too
    write [id] @<area>: <LaTeX>    writes in a named area of the slide showing
    note [id] @<area>: <text>
    mark: <style> slide.<name>     marks a named item or area of the slide
    open: <https address>          opens the address in a new tab of the shared screen
    prepare: <https address>       opens it in a new tab without switching to it
    tab: <number>                  switches to that tab
    scroll: <pixels>               the shared screen scrolls down (or up, if negative)

Figures, drawn exactly by each browser (`figures.py` says how they are written):
    plot [id]: y = x^2, y = 2x + 1          a graph of one or more expressions in x
    plot [id]: sin(x) | x 0 to 2pi | points (1, 2) A
                                   with the range of x, of y, and points to mark
    table [id]: x | 1 | 2 / y | 1 | 4       a table: ` / ` between rows, | between cells
    flowchart [id]: A --> B --> C  boxes and arrows, laid out by the browser. Statements
                                   have ; between them: `TD; A[Charge] --> B{Ready?}`
    draw [id]: <description>       a diagram drawn now, by the drawing model. Its place
                                   is kept at once and it appears when it is ready
    point: <id>[.part]             a pointer beside that line, to show what is being
    point: off                     talked about. It stays until it is moved or put away
    point: slide.<name>            a pointer at a named item, area or part of the slide
                                   showing. `point: off` puts both pointers away

Pictures and videos (`media.py` says how files and addresses are written):
    image [id]: <file>             a picture from lesson prep, as a line on the board
    image [id] @<area>: <file>     or in a named area of the slide showing
    generate [id]: <description>   a picture made now, by the image model. Its place is
    generate [id] @<area>: ...     kept at once and the picture appears when it is ready
    video: <file | address>        loads a video: a file from lesson prep, or a YouTube
                                   or Twitch address
    show: video | board            the video is a source like the others; alone, it
                                   fills the stage. A slide can hold one too (`deck.py`)
    play:                          plays the video in view, while the lecturer carries on
    play: for <seconds>            plays it and waits that long while the class watches,
                                   then stops it
    play: at <time> [for <seconds>]    from that moment: 1:20, or a number of seconds
    stop:                          stops the video where it is
    sound: <file>                  plays a sound file from lesson prep (.mp3, .m4a, .ogg,
                                   .opus, .wav) to the class, once. Never an address
    sound: off                     stops it

Groups (`room/groups.py`): the class splits, and each group has its own lecturer.
    split: <how> [<minutes>] | <title> = <what> | <title> = <what> ...
        how:   choose    each student picks a group
               random    students are put in groups by chance
               helper    a human helper puts each student in a group
        what:  a prepared lesson, as <course>/<lesson>, or an instruction for a
               lecturer who teaches the group live from this lesson's prep
    split: one <student> [<minutes>] | <title> = <instruction>
        takes one student aside while the class goes on. For the live teacher only,
        and a helper must agree to it first.
    regroup: [<title>]             ends the groups, or that one, and brings them back
A split needs a human helper for each group. Without them it is not done.

Who may speak:
    mic: hands                     students raise a hand and are given the floor in turn
    mic: open [what was asked]     any student may unmute, to answer or discuss
    mic: closed                    only staff can speak

Polls, shown in the chat:
    poll: <question> | <option> | <option> ...    two to six options
    poll: close

A thinking pause ends early when every student has pressed done (a reaction).

When a step happens. Every step that changes what the class is looking at goes with
something that is said, in one of two places:

    say: Here is the full table. [step: 2] Each row becomes a dot on the graph.
    write g: g(x) = 3x + 1

- Inside the words of a `say`, in square brackets: it happens at that point in the
  words, as the words after it begin. It is written exactly as it would be on a line
  of its own. This is how a slide is changed, or a line marked, at the moment it is
  talked about. The steps that may be written so are the ones that change what is
  shown at once: slides, slide, step, show, mark, point, erase, write, note, image,
  sound.
  (Nothing that makes the class wait, starts a new page, or needs a model.)
- On a line of its own after a `say`: it belongs to that `say`, and happens as its
  last sentence begins, or, if there are steps inside that sentence, with the last of
  them. So a `write` goes after the sentence that introduces it.

Steps before any `say` happen on their own, before anything is said.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .figures import FigureError, parse_flowchart, parse_plot, parse_table
from .media import is_picture_file, is_video, sound_file
from .media import seconds as read_time

MARK_STYLES = ("highlight", "underline", "box", "dim", "clear")
STAGE_VERBS = ("show", "slides", "slide", "newslide", "step", "video", "play", "stop", "sound")
MOST_NEW_SLIDES = 40  # slides one class may make
PICTURE_VERBS = ("image", "generate", "draw")
MADE_VERBS = ("generate", "draw")  # pictures made during the class, by a model
FIGURE_VERBS = ("plot", "table", "flowchart")
SPLITS = ("choose", "random", "helper", "one")
MIC_MODES = ("closed", "hands", "open")
SCREEN_VERBS = ("open", "prepare", "tab", "scroll")
SOURCES = ("board", "slides", "screen", "video")
# Steps that may be written inside the words of a `say`, to happen at that point in
# them: the ones that change what the class is looking at, at once.
INLINE_VERBS = (
    "slides",
    "slide",
    "step",
    "show",
    "mark",
    "point",
    "erase",
    "write",
    "note",
    "image",
    "sound",
)
# Every other word that begins a step. Square brackets round one of these inside a
# `say` are a step in the wrong place, and are said so; round anything else they are
# words like any others.
OTHER_VERBS = (
    "say", "pause", "title", "clear", "page", "gap", "column", "video", "play", "stop",
    "split", "regroup", "open", "prepare", "tab", "scroll", "poll", "mic",
    "plot", "table", "flowchart", "draw", "generate",
)  # fmt: skip
_PLACE = re.compile(r"^(?P<slide>\d{1,3})\.(?P<step>\d{1,2})$")  # a slide and a step: 4.2

_LINE = re.compile(
    # An id may be written in square brackets (`write [g]: ...`): the description of
    # the format shows it so, to say that it is optional, and a model takes that as read.
    r"^(?P<verb>[a-z]+)(?:[ \t]+\[?(?P<id>[A-Za-z][\w-]*)\]?)?(?:[ \t]+@(?P<at>[A-Za-z][\w-]*))?"
    r"[ \t]*:[ \t]?(?P<rest>.*)$"
)
_DECK = re.compile(r"^[a-z0-9-]+/[a-z0-9-]+$")
_TARGET = re.compile(r"^(?P<id>[A-Za-z][\w-]*)(?:\.(?P<part>[A-Za-z][\w-]*))?$")


class StepError(ValueError):
    pass


def _number(text: str) -> bool:
    """Plain digits. (`isdigit` alone is true for some characters `int` cannot read.)"""
    return text.isascii() and text.isdigit()


@dataclass
class Step:
    verb: str
    text: str = ""  # say: sentence(s). write: LaTeX. note/title: plain text. pause: reason
    id: str = ""  # write/note: the line's id. mark/erase: the target line
    part: str = ""  # mark: a named part inside the line ("" means the whole line)
    style: str = ""  # mark
    seconds: float = 0.0  # pause
    page: int = 0  # page: the number of the page to show
    on: str = "board"  # write/note/mark: "board", or "slide" for the slide showing
    area: str = ""  # write/note on a slide: the named area to write in
    rows: list[list[dict[str, object]]] = field(default_factory=list)  # show: rows of panes
    options: list[str] = field(default_factory=list)  # poll: the choices
    amount: int = 0  # scroll: pixels. tab: the tab's number
    col: int = 0  # write/note: 0 is the first column, 1 the second
    beside: str = ""  # write/note: the line this one starts level with
    space: bool = False  # write/note: leave a gap above this line
    start: float = -1.0  # play: the moment to play from, in seconds (-1: where it is)
    groups: list[tuple[str, str]] = field(default_factory=list)  # split: title, what
    figure: dict[str, object] | None = None  # plot/table: what is drawn, as data
    # say: the steps written inside its words, each with the place in `text` (a count
    # of characters) where it happens: as the words from there on begin.
    inline: list[tuple[int, Step]] = field(default_factory=list)
    line_no: int = 0


@dataclass
class StepParser:
    """Parses step lines one at a time, so it works on a live stream too."""

    strict: bool = True  # scripts: raise on a bad line. live writer: skip it.
    _auto: int = 0
    _seen: set[str] = field(default_factory=set)  # line ids on the page showing
    _line_no: int = 0
    _top: int = 0  # the newest page's number
    _titled: dict[str, tuple[int, set[str]]] = field(default_factory=dict)  # title -> page
    _inked: set[str] = field(default_factory=set)  # line ids written on slides
    _col: int = 0  # the column being written in
    _beside: str = ""  # the line the next right-column line starts level with
    _space: bool = False  # a gap is owed before the next line
    _made: int = 0  # slides made during the class
    # Not strict: what was wrong with steps inside a `say` that were left out. The
    # words are still said. Whoever feeds the lines reads this and empties it.
    problems: list[str] = field(default_factory=list)

    def _new_page(self, title: str = "") -> None:
        self._top += 1
        self._seen = set()
        self._col, self._beside, self._space = 0, "", False
        if title:
            self._titled[title.casefold()] = (self._top, self._seen)

    def _stage_rows(self, text: str) -> list[list[dict[str, object]]]:
        """Read `slides 2 | board / screen` into rows of panes."""
        rows: list[list[dict[str, object]]] = []
        for row_text in text.split("/"):
            row: list[dict[str, object]] = []
            for pane_text in row_text.split("|"):
                words = pane_text.split(maxsplit=1)
                if not words or words[0] not in SOURCES:
                    raise self._fail(f"show: sources are {', '.join(SOURCES)}")
                pane: dict[str, object] = {"source": words[0]}
                if len(words) == 2:
                    which = words[1].strip()
                    if words[0] == "slides" and _number(which) and int(which) >= 1:
                        pane["slide"] = int(which)  # this slide, whichever is current
                    elif words[0] == "board" and which.casefold() in self._titled:
                        pane["page"] = self._titled[which.casefold()][0]  # that page
                    else:
                        raise self._fail(f"show: cannot show {pane_text.strip()!r}")
                row.append(pane)
            rows.append(row)
        panes = [pane for row in rows for pane in row]
        if len(panes) > 9:
            raise self._fail("show: nine things at most")
        if sum(1 for pane in panes if pane["source"] == "screen") > 1:
            raise self._fail("show: the shared screen can be shown once")
        if sum(1 for pane in panes if pane["source"] == "video") > 1:
            raise self._fail("show: the video can be shown once")
        return rows

    def feed(self, line: str) -> Step | None:
        self._line_no += 1
        line = line.strip()
        if not line or line.startswith("#"):
            return None
        try:
            return self._parse(line)
        except StepError:
            if self.strict:
                raise
            return None
        except ValueError as e:
            # Something no check foresaw. A script is told; a live writer's line is skipped.
            if self.strict:
                raise self._fail(f"could not be read: {e}") from e
            return None

    def _fail(self, msg: str) -> StepError:
        return StepError(f"line {self._line_no}: {msg}")

    def _inline(self, words: str) -> tuple[str, list[tuple[int, Step]]]:
        """Take the steps written inside a `say` out of its words.

        `Here it is. [step: 2] Each row is a dot.` gives the words `Here it is. Each
        row is a dot.` and the step, with its place: 12, where "Each" begins. A step
        after the last word has its place at the end of the words.

        Square brackets round anything that is not a step are left as words. A step
        that cannot be read is an error in a script. From a live writer it is left
        out, and why is kept in `problems`: the sentence is still worth saying.
        """
        text = ""
        inline: list[tuple[int, Step]] = []
        waiting: list[Step] = []  # steps read, whose place is where the next words begin

        def add(piece: str) -> None:
            nonlocal text
            piece = " ".join(piece.split())
            if not piece:
                return
            if text and piece[0] not in ".,;:!?)":
                text += " "
            inline.extend((len(text), step) for step in waiting)
            waiting.clear()
            text += piece

        start = i = 0
        while i < len(words):
            if words[i] != "[":
                i += 1
                continue
            end = _closing(words, i)
            if end < 0:
                # A bracket inside it that is never closed, as in LaTeX's [0, 1): the
                # first closing bracket ends it.
                end = words.find("]", i)
            inner = _as_step(words[i + 1 : end].strip()) if end > 0 else ""
            m = _LINE.match(inner)
            if not m or m["verb"] not in (*INLINE_VERBS, *OTHER_VERBS):
                i += 1  # not a step: words in brackets
                continue
            add(words[start:i])
            start = i = end + 1
            try:
                if m["verb"] not in INLINE_VERBS:
                    raise self._fail(
                        f"{m['verb']} cannot go inside a say: write it on a line of its own"
                    )
                step = self._parse(inner)
            except StepError as e:
                if self.strict:
                    raise
                self.problems.append(f"[{inner}]: {str(e).partition(': ')[2] or e}")
                continue
            if step is not None:
                waiting.append(step)
        add(words[start:])
        inline.extend((len(text), step) for step in waiting)
        return text, inline

    def _parse(self, line: str) -> Step | None:
        m = _LINE.match(line)
        if not m:
            raise self._fail(f"not a step: {line!r}")
        verb, ident, rest = m["verb"], m["id"] or "", m["rest"].strip()
        area = m["at"] or ""
        n = self._line_no
        if area and verb not in ("write", "note", *PICTURE_VERBS, *FIGURE_VERBS):
            raise self._fail("only lines that write or draw something take an @area")

        if verb == "say":
            if ident or not rest:
                raise self._fail("say takes text and no id")
            text, inline = self._inline(rest)
            if not text and (self.strict or not inline):
                raise self._fail("say takes words: a step alone goes on a line of its own")
            # (From a live writer, a `say` with steps and no words still has its steps
            # done: what it asked for is clear, and the class is waiting to see it.)
            return Step("say", text=text, inline=inline, line_no=n)

        if verb in ("write", "note", *PICTURE_VERBS, *FIGURE_VERBS):
            if not rest:
                raise self._fail(f"{verb} needs content")
            figure = None
            if verb in FIGURE_VERBS:
                try:
                    if verb == "flowchart":
                        figure = {"chart": parse_flowchart(rest)}
                    else:
                        figure = parse_plot(rest) if verb == "plot" else parse_table(rest)
                except FigureError as e:
                    raise self._fail(f"{verb}: {e}") from None
            if verb == "image" and not is_picture_file(rest):
                raise self._fail("image takes a picture file from lesson prep, such as cell.jpg")
            if verb in MADE_VERBS and len(rest) > 600:
                raise self._fail(f"{verb} takes a description of 600 characters at most")
            # A part's name becomes an attribute in the page, so it must be a plain word.
            for name in re.findall(r"\\part\{([^}]*)\}", rest) if verb == "write" else []:
                if not re.fullmatch(r"[A-Za-z][\w-]*", name):
                    raise self._fail(f"a part name must be one plain word, not {name!r}")
            seen = self._inked if area else self._seen
            if not ident:
                self._auto += 1
                ident = f"_{self._auto}"
            elif ident in self._seen or ident in self._inked or ident == "slide":
                raise self._fail(f"id {ident!r} is already in use")
            seen.add(ident)
            if area:
                return Step(
                    verb, text=rest, id=ident, on="slide", area=area, figure=figure, line_no=n
                )
            step = Step(verb, text=rest, id=ident, figure=figure, line_no=n)
            step.col, step.beside, step.space = self._col, self._beside, self._space
            self._beside, self._space = "", False
            return step

        if verb == "gap":
            if ident or rest:
                raise self._fail("gap takes nothing after it")
            self._space = True
            return None

        if verb == "column":
            words = rest.split()
            if ident or not words or words[0] not in ("left", "right"):
                raise self._fail("column takes left or right")
            if words[0] == "left":
                if len(words) != 1:
                    raise self._fail("column: left takes nothing after it")
                self._col, self._beside = 0, ""
                return None
            if len(words) == 1:
                self._col, self._beside = 1, ""
            elif len(words) == 3 and words[1] == "beside" and words[2] in self._seen:
                self._col, self._beside = 1, words[2]
            else:
                raise self._fail("column: right, or column: right beside <a line on the board>")
            return None

        if verb == "title":
            if ident or not rest:
                raise self._fail("title takes text and no id")
            self._new_page(rest)
            return Step("title", text=rest, line_no=n)

        if verb == "clear":
            self._new_page()
            return Step("clear", line_no=n)

        if verb == "page":
            found = self._titled.get(rest.casefold()) if not ident else None
            if not found:
                raise self._fail(f"page: no earlier page is titled {rest!r}")
            number, self._seen = found
            self._col, self._beside, self._space = 0, "", False
            return Step("page", text=rest, page=number, line_no=n)

        if verb == "erase":
            target = ident or rest
            if target in self._inked:
                # A line the lecturer wrote on a slide.
                self._inked.discard(target)
                return Step("erase", id=target, on="slide", line_no=n)
            if target not in self._seen:
                raise self._fail(f"erase: nothing called {target!r} on the board")
            self._seen.discard(target)
            return Step("erase", id=target, line_no=n)

        if verb == "mark":
            if ident:
                raise self._fail("mark is written as `mark: <style> <target>`")
            words = rest.split()
            if not words or words[0] not in MARK_STYLES:
                raise self._fail(f"mark style must be one of {', '.join(MARK_STYLES)}")
            style = words[0]
            if len(words) == 1:
                if style != "clear":
                    raise self._fail("mark needs a target")
                return Step("mark", style="clear", line_no=n)
            t = _TARGET.match(words[1]) if len(words) == 2 else None
            if not t:
                raise self._fail(f"bad mark target: {' '.join(words[1:])!r}")
            part = t["part"] or ""
            if t["id"] == "slide":
                # A named item or area of the slide showing. The deck is not known
                # here, so a wrong name is simply not drawn.
                return Step("mark", style=style, id="slide", part=part, on="slide", line_no=n)
            if t["id"] in self._inked:
                return Step("mark", style=style, id=t["id"], part=part, on="slide", line_no=n)
            if t["id"] not in self._seen:
                raise self._fail(f"mark: nothing called {t['id']!r} on the board")
            return Step("mark", style=style, id=t["id"], part=part, line_no=n)

        if verb == "point":
            if ident:
                raise self._fail("point takes a line on the board, or off")
            if rest == "off":
                return Step("point", line_no=n)
            t = _TARGET.match(rest)
            if t and t["id"] == "slide" and t["part"]:
                # A part of the slide showing. As for mark, a wrong name is not drawn.
                return Step("point", id="slide", part=t["part"], on="slide", line_no=n)
            if not t or t["id"] not in self._seen:
                raise self._fail(f"point: nothing called {rest!r} on the board")
            return Step("point", id=t["id"], part=t["part"] or "", line_no=n)

        if verb == "show":
            rows = [] if ident else self._stage_rows(rest)
            if not rows:
                raise self._fail("show takes sources with | between them, and / between rows")
            return Step("show", rows=rows, line_no=n)

        if verb == "slides":
            if ident or not _DECK.match(rest):
                raise self._fail("slides takes a deck name, as <course>/<deck>")
            self._inked = set()
            return Step("slides", text=rest, line_no=n)

        if verb == "step":
            if ident or not (
                rest in ("next", "back", "replay") or (_number(rest) and int(rest) >= 1)
            ):
                raise self._fail("step takes a number, next, back or replay")
            return Step("step", text=rest, line_no=n)

        if verb == "slide" and not ident and rest.split(maxsplit=1)[:1] == ["new"]:
            title = rest[3:].strip()
            if not title or len(title) > 120:
                raise self._fail("a new slide needs a title: `slide: new <title>`")
            self._made += 1
            if self._made > MOST_NEW_SLIDES:
                raise self._fail(f"a class can make {MOST_NEW_SLIDES} slides at most")
            return Step("newslide", text=title, line_no=n)

        if verb == "slide":
            # A number, a number and a step (4.2), next, back, or a slide's title. Which
            # slides there are is not known here: the stage says if there is no such one.
            place = _PLACE.match(rest)
            if ident or not rest or len(rest) > 120 or (place and 0 in map(int, place.groups())):
                raise self._fail(
                    "slide takes a number, a number and step (4.2), a title, next, back, "
                    "or new <title>"
                )
            if _number(rest) and int(rest) < 1:
                raise self._fail("slides are numbered from 1")
            return Step("slide", text=rest, line_no=n)

        if verb == "video":
            if ident or not is_video(rest):
                raise self._fail(
                    "video takes a video file from lesson prep, or a YouTube or Twitch address"
                )
            return Step("video", text=rest, line_no=n)

        if verb == "play":
            # play: [at <time>] [for <seconds>]
            words = rest.split()
            start, watch = -1.0, 0.0
            try:
                if ident or len(words) not in (0, 2, 4):
                    raise ValueError
                for name, value in zip(words[::2], words[1::2], strict=True):
                    amount = read_time(value)
                    if amount is None:
                        raise ValueError
                    if name == "at":
                        start = amount
                    elif name == "for" and 0 < amount <= 1800:
                        watch = amount
                    else:
                        raise ValueError
            except ValueError:
                raise self._fail("play is written as `play: [at <time>] [for <seconds>]`") from None
            return Step("play", start=start, seconds=watch, line_no=n)

        if verb == "sound":
            if ident:
                raise self._fail("sound takes a sound file, or off")
            if rest != "off" and not sound_file(rest, "-"):
                raise self._fail("sound takes a sound file from lesson prep, such as bells.mp3")
            return Step("sound", text=rest, line_no=n)

        if verb == "stop":
            if ident or rest:
                raise self._fail("stop takes nothing after it")
            return Step("stop", line_no=n)

        if verb == "split":
            # split: <how> [<student>] [<minutes>] | <title> = <what> | ...
            pieces = [piece.strip() for piece in rest.split("|")]
            words = pieces[0].split()
            how = words[0] if words else ""
            who = words.pop(1) if how == "one" and len(words) > 1 else ""
            groups = [tuple(x.strip() for x in g.split("=", 1)) for g in pieces[1:]]
            try:
                if ident or how not in SPLITS or len(words) > 2 or (how == "one") != bool(who):
                    raise ValueError
                minutes = float(words[1]) if len(words) == 2 else (5 if how == "one" else 10)
                wanted = (1, 1) if how == "one" else (2, 6)
                if not 0 < minutes <= 120 or not wanted[0] <= len(groups) <= wanted[1]:
                    raise ValueError
                if any(
                    len(g) != 2 or not all(g) or len(g[0]) > 60 or len(g[1]) > 600 for g in groups
                ):
                    raise ValueError
                if len({g[0].casefold() for g in groups}) != len(groups):
                    raise ValueError
            except ValueError:
                raise self._fail(
                    "split is written as `split: choose|random|helper [minutes] | title = what "
                    "| title = what`, or `split: one <student> [minutes] | title = what`"
                ) from None
            return Step(
                "split",
                style=how,
                text=who,
                seconds=minutes * 60,
                groups=groups,
                line_no=n,  # type: ignore[arg-type]
            )

        if verb == "regroup":
            if ident:
                raise self._fail("regroup takes a group's title, or nothing")
            return Step("regroup", text=rest, line_no=n)

        if verb in ("open", "prepare"):
            if ident or not re.match(r"^https?://[^\s]+$", rest):
                raise self._fail(f"{verb} takes an http or https address")
            return Step(verb, text=rest, line_no=n)

        if verb == "tab":
            if ident or not (_number(rest) and 1 <= int(rest) <= 20):
                raise self._fail("tab takes the number of a tab, counting from 1")
            return Step("tab", amount=int(rest), line_no=n)

        if verb == "poll":
            if ident:
                raise self._fail("poll takes a question and options, with | between them")
            if rest == "close":
                return Step("poll", style="close", line_no=n)
            parts = [part.strip() for part in rest.split("|")]
            if not 3 <= len(parts) <= 7 or not all(parts) or any(len(p) > 200 for p in parts):
                raise self._fail(
                    "poll takes a question and two to six options, with | between them"
                )
            return Step("poll", text=parts[0], options=parts[1:], line_no=n)

        if verb == "mic":
            words = rest.split(maxsplit=1)
            if ident or not words or words[0] not in MIC_MODES:
                raise self._fail(f"mic takes one of {', '.join(MIC_MODES)}")
            return Step("mic", style=words[0], text=words[1] if len(words) > 1 else "", line_no=n)

        if verb == "scroll":
            try:
                amount = int(rest)
            except ValueError:
                raise self._fail("scroll takes a number of pixels") from None
            if ident or not -20000 <= amount <= 20000:
                raise self._fail("scroll takes a number of pixels")
            return Step("scroll", amount=amount, line_no=n)

        if verb == "pause":
            words = rest.split(maxsplit=1)
            try:
                seconds = float(words[0])
            except (IndexError, ValueError):
                raise self._fail("pause needs a number of seconds") from None
            if not 0 < seconds <= 600:
                raise self._fail("pause must be between 0 and 600 seconds")
            return Step(
                "pause", seconds=seconds, text=words[1] if len(words) > 1 else "", line_no=n
            )

        raise self._fail(f"unknown step {verb!r}")


def _as_step(inner: str) -> str:
    """Square brackets that hold a step as a model may write it: the verb with a
    capital (`[Step: 2]`), or the colon left out of a slide or step (`[slide 3.2]`).
    Anything else is as it was."""
    m = re.match(r"^([A-Za-z]+)(.*)$", inner, re.DOTALL)
    if not m or m[1].lower() not in (*INLINE_VERBS, *OTHER_VERBS):
        return inner
    verb, rest = m[1].lower(), m[2]
    if verb in ("slide", "step") and re.fullmatch(
        r"\s+\d+(?:\.\d+)?|\s+(?:next|back|replay)", rest
    ):
        return f"{verb}:{rest}"
    return verb + rest


def _closing(text: str, opening: int) -> int:
    """Where the square bracket opened at `opening` is closed, or -1. Brackets inside
    it (as in the LaTeX of a `write`) are counted."""
    depth = 0
    for i in range(opening, len(text)):
        if text[i] == "[":
            depth += 1
        elif text[i] == "]":
            depth -= 1
            if depth == 0:
                return i
    return -1


def parse_steps(text: str, *, strict: bool = True) -> list[Step]:
    parser = StepParser(strict=strict)
    return [s for line in text.splitlines() if (s := parser.feed(line))]
