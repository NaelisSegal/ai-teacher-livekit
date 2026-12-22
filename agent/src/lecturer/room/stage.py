"""The stage: what students are looking at.

The lecturer chooses what is on it: the board, slides, a shared screen, or two of
them side by side. Like the board, the stage is changed only by events, so a
browser can rebuild it from a snapshot. The browser has the same rules in
`web/lib/classroom/store.ts`; keep the two in step.

The shared screen's picture is a video track. Only whether it is on, and the
address it shows, are kept here.

A deck comes from lesson prep, and the lecturer can add to it as the class goes: a
new slide (`slide: new`), and lines in a slide's own body (written `@slide`), which
sit under what the slide had. Like everything else on the stage these are events, so
someone who joins late sees the slides as they are now.

A slide can have steps, and each slide keeps the step it is at. A step is only a
number: the browser makes the slide look as it does at that step, however it got there.
`seen` is the furthest step of each slide that the class has been shown, so that a
student who looks back is not shown what has not come yet.

A video (a file from lesson prep, or one on YouTube or Twitch) is not sent by the
lecturer at all. Each browser plays it for itself, and the lecturer only says which
video, whether it is playing, and from what moment. So it plays smoothly and with its
sound, and someone who joins late is put at the right moment. There is one video at a
time. It is seen in a `video` pane of the stage, or in a slide that holds it.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field, replace
from typing import Any

from ..script.deck import load_deck
from ..script.media import sound_file, video_ref
from ..script.steps import FIGURE_VERBS, PICTURE_VERBS, Step
from .board import picture_event, reveal_ms


@dataclass
class Stage:
    # Rows of panes, left to right and top to bottom. A pane is a source, and may
    # be fixed to one slide or one board page.
    rows: list[list[dict[str, Any]]] = field(default_factory=lambda: [[{"source": "board"}]])
    deck: dict[str, Any] | None = None
    slide: int = 1  # the number of the slide showing, from 1
    # Per slide: what the lecturer has written on it, and marks on its named parts.
    ink: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    marks: dict[int, dict[str, str]] = field(default_factory=dict)
    # Per slide: the named item, area or part the lecturer is pointing at.
    pointer: dict[int, str] = field(default_factory=dict)
    # The sound playing, or last played: its file, and how many have been started, so
    # a browser knows a new one has. One who joins later does not hear it.
    sound: dict[str, Any] = field(default_factory=lambda: {"src": None, "plays": 0})
    # Per slide: the step it is `at` (1 if it is not here), and how many times the
    # change to a step has been shown again (`plays`), so browsers know to do it.
    steps: dict[int, dict[str, int]] = field(default_factory=dict)
    seen: dict[int, int] = field(default_factory=dict)  # per slide: the furthest step shown
    # The shared screen's tabs, as a browser's tab strip would show them.
    screen: dict[str, Any] = field(
        default_factory=lambda: {"on": False, "tabs": [], "active": 0, "failed": False}
    )
    # The video: which one (None if none is loaded), whether it is playing, and the
    # moment it was at when it last started or stopped. `quiet`: the lecturer is
    # talking over it, so browsers turn it down.
    video: dict[str, Any] = field(
        default_factory=lambda: {"src": None, "playing": False, "position": 0.0, "quiet": False}
    )
    _since: float = 0.0  # when it last started playing, by this machine's clock

    def video_position(self) -> float:
        """The moment the video is at now, in seconds."""
        position = float(self.video["position"])
        if self.video["playing"]:
            position += max(0.0, time.time() - self._since)
        return round(position, 1)

    def video_in_view(self) -> dict[str, Any] | None:
        """The video the class can see: the one in the video pane, or the one on a
        slide that is showing. `play:` means this one."""
        panes = [pane for row in self.rows for pane in row]
        if not any(pane["source"] == "video" for pane in panes) and self.deck:
            for pane in panes:
                if pane["source"] != "slides":
                    continue
                n = pane.get("slide", self.slide)
                if 1 <= n <= self.slide_count():
                    for item in self.deck["slides"][n - 1]["items"]:
                        if item["kind"] == "video" and item.get("step", 1) <= self.step_at(n):
                            return dict(item["video"])
        return self.video["src"]

    def snapshot(self) -> dict[str, Any]:
        return {
            "video": {**self.video, "position": self.video_position()},
            "rows": [[dict(pane) for pane in row] for row in self.rows],
            "deck": self.deck,
            "slide": self.slide,
            # Copies: a snapshot is a picture of the stage as it was, and what is made
            # from one (a late joiner's stage, or the copy the next sentence's steps
            # are worked out on) must not write on this one.
            "ink": {
                str(n): [{**line, "marks": dict(line["marks"])} for line in lines]
                for n, lines in self.ink.items()
                if lines
            },
            "marks": {str(n): dict(marks) for n, marks in self.marks.items() if marks},
            "pointer": {str(n): name for n, name in self.pointer.items() if name},
            "sound": dict(self.sound),
            "steps": {str(n): dict(step) for n, step in self.steps.items()},
            "seen": {str(n): step for n, step in self.seen.items()},
            "screen": dict(self.screen),
        }

    @classmethod
    def from_snapshot(cls, snap: dict[str, Any]) -> Stage:
        return cls(
            rows=[[dict(pane) for pane in row] for row in snap["rows"]],
            deck=snap["deck"],
            slide=snap["slide"],
            ink={
                int(n): [{**line, "marks": dict(line["marks"])} for line in lines]
                for n, lines in snap["ink"].items()
            },
            marks={int(n): dict(marks) for n, marks in snap["marks"].items()},
            pointer={int(n): name for n, name in snap.get("pointer", {}).items()},
            sound=dict(snap.get("sound") or cls().sound),
            steps={int(n): dict(step) for n, step in snap.get("steps", {}).items()},
            seen={int(n): step for n, step in snap.get("seen", {}).items()},
            screen=dict(snap["screen"]),
            video=dict(snap.get("video") or cls().video),
            _since=time.time(),
        )

    def slide_count(self) -> int:
        return len(self.deck["slides"]) if self.deck else 0

    def showing(self) -> dict[str, Any] | None:
        """The current slide, as browsers have it."""
        return self.deck["slides"][self.slide - 1] if self.deck else None

    def step_count(self, n: int) -> int:
        if not self.deck or not 1 <= n <= self.slide_count():
            return 1
        return int(self.deck["slides"][n - 1].get("steps", 1))

    def step_at(self, n: int) -> int:
        return self.steps.get(n, {}).get("at", 1)

    def visible_slides(self) -> list[int]:
        return list(
            dict.fromkeys(
                n
                for row in self.rows
                for pane in row
                if pane["source"] == "slides"
                and 1 <= (n := pane.get("slide", self.slide)) <= self.slide_count()
            )
        )

    def apply(self, ev: dict[str, Any]) -> None:
        self._apply(ev)
        for n in self.visible_slides():
            self.seen[n] = max(self.seen.get(n, 0), self.step_at(n))

    def _apply(self, ev: dict[str, Any]) -> None:
        t = ev["type"]
        if t == "stage.show":
            self.rows = [[dict(pane) for pane in row] for row in ev["rows"]]
        elif t == "slides.load":
            self.deck, self.slide, self.ink, self.marks = ev["deck"], 1, {}, {}
            self.steps, self.seen, self.pointer = {}, {}, {}
        elif t == "slides.step":
            if 1 <= ev["at"] <= self.step_count(self.slide):
                plays = self.steps.get(self.slide, {}).get("plays", 0)
                self.steps[self.slide] = {
                    "at": ev["at"],
                    "plays": plays + (1 if ev.get("replay") else 0),
                }
        elif t == "slides.go":
            if 1 <= ev["n"] <= self.slide_count():
                self.slide = ev["n"]
        elif t == "slides.add":
            # A slide made during the class goes at the end, and is shown. The deck is
            # made anew, not added to: a deck from lesson prep is shared by every
            # class that loads it.
            deck = self.deck or {"id": "live", "title": "", "slides": []}
            slide = {"title": ev["slide"]["title"], "items": [], "areas": {}}
            self.deck = {**deck, "slides": [*deck["slides"], slide]}
            self.slide = len(self.deck["slides"])
        elif t == "slides.erase":
            for n, lines in self.ink.items():
                self.ink[n] = [line for line in lines if line["id"] != ev["id"]]
        elif t == "slides.write":
            line = {k: ev[k] for k in ("id", "kind", "content", "area")}
            if ev.get("figure") is not None:
                line["figure"] = ev["figure"]
            if ev["kind"] == "image":
                line.update(alt=ev.get("alt", ""), pending=ev.get("pending", False), failed=False)
            self.ink.setdefault(self.slide, []).append({**line, "marks": {}})
        elif t == "slides.fill":
            # The picture may be ready after the lecturer has moved to another slide.
            for lines in self.ink.values():
                for line in lines:
                    if line["id"] == ev["id"] and line.get("pending"):
                        line.update(
                            content=ev.get("content", ""),
                            pending=False,
                            failed=bool(ev.get("failed")),
                        )
        elif t == "video.load":
            self.video = {
                "src": ev["src"],
                "playing": False,
                "position": float(ev.get("position", 0)),
                "quiet": False,
            }
        elif t == "video.play":
            self.video = {
                **self.video,
                "playing": True,
                "position": float(ev["position"]),
                "quiet": bool(ev.get("quiet")),
            }
            self._since = float(ev.get("t") or time.time())
        elif t == "video.stop":
            self.video = {
                **self.video,
                "playing": False,
                "position": float(ev["position"]),
                "quiet": False,
            }
        elif t == "slides.mark":
            self._mark(ev)
        elif t == "slides.point":
            # One pointer at a time.
            self.pointer = {self.slide: ev["name"]} if ev.get("name") else {}
        elif t == "sound.play":
            self.sound = {"src": ev["src"], "plays": self.sound["plays"] + 1}
        elif t == "sound.stop":
            self.sound = {**self.sound, "src": None}
        elif t == "screen.state":
            self.screen = {
                "on": ev["on"],
                "tabs": ev.get("tabs", []),
                "active": ev.get("active", 0),
                "failed": ev.get("failed", False),
            }

    def _mark(self, ev: dict[str, Any]) -> None:
        style, part = ev["style"], ev.get("part", "")
        if ev.get("id"):  # a line the lecturer wrote on the slide
            for line in self.ink.get(self.slide, []):
                if line["id"] == ev["id"]:
                    if style == "clear":
                        line["marks"].pop(part, None)
                    else:
                        line["marks"][part] = style
        elif ev.get("name"):  # a named item or area of the slide itself
            marks = self.marks.setdefault(self.slide, {})
            if style == "clear":
                marks.pop(ev["name"], None)
            else:
                marks[ev["name"]] = style
        elif style == "clear":
            self.marks.pop(self.slide, None)
            for line in self.ink.get(self.slide, []):
                line["marks"].clear()


def _step_sound(
    slide: dict[str, Any] | None, at: int, forward: bool = True
) -> list[dict[str, Any]]:
    """The sound a slide plays on reaching step `at`, going forward."""
    src = (slide or {}).get("sounds", {}).get(str(at))
    return [{"type": "sound.play", "src": src}] if src and forward else []


def _show_with_sound(stage: Stage, event: dict[str, Any]) -> list[dict[str, Any]]:
    """Play the opening cue only when a slide first becomes visible, including fixed panes."""
    after = replace(stage, seen=dict(stage.seen))
    after.apply(event)
    already_seen = {} if event["type"] == "slides.load" else stage.seen
    out = [event]
    for n in after.visible_slides():
        if n not in already_seen and after.step_at(n) == 1 and after.deck:
            out.extend(_step_sound(after.deck["slides"][n - 1], 1))
    return out


def _named(slide: dict[str, Any] | None, name: str, to: str) -> None:
    """Check that the slide showing has an item, area or part of this name. If it has
    not, nothing would be drawn, and the teacher would go on as if it had been: so it
    is an error the teacher is told, with the names there are."""
    if not name:
        return
    if slide is None:
        raise ValueError(f"there is no slide showing to {to} anything on")
    names = [
        *(str(item["name"]) for item in slide.get("items", []) if item.get("name")),
        *slide.get("areas", {}),
        *slide.get("parts", []),
    ]
    if name not in names:
        there = f"it has: {', '.join(names)}" if names else "nothing on it has a name"
        raise ValueError(f"the slide showing has nothing called {name!r} to {to} ({there})")


def slide_place(text: str, stage: Stage) -> tuple[int, int | None]:
    """The slide, and the step if one is given, that a `slide:` step asks for.

    `7`, `7.2`, `next`, `back`, or a title: the slide of that title, or failing that
    the only one whose title has those words in it. A slide or step that is not there
    is an error that says what is there, for the teacher to be told. Showing the
    nearest one would be showing something the teacher did not mean.
    """
    count = stage.slide_count()
    if count == 0:
        raise ValueError("there are no slides loaded")
    at: int | None = None
    if text in ("next", "back"):
        n = stage.slide + (1 if text == "next" else -1)
        if not 1 <= n <= count:
            raise ValueError(f"there is no slide {text} from slide {stage.slide} of {count}")
        return n, None
    place = re.fullmatch(r"(\d+)(?:\.(\d+))?", text)
    if place:
        n, at = int(place[1]), int(place[2]) if place[2] else None
        if not 1 <= n <= count:
            raise ValueError(f"there is no slide {n}: the deck has {count}")
    else:
        titles = [str(s["title"]).casefold() for s in stage.deck["slides"]]  # type: ignore[index]
        want = " ".join(text.casefold().split())
        found = [i for i, title in enumerate(titles, 1) if title == want]
        found = found or [i for i, title in enumerate(titles, 1) if want in title]
        if len(found) != 1:
            which = ", ".join(f"{i} ({stage.deck['slides'][i - 1]['title']})" for i in found[:4])  # type: ignore[index]
            raise ValueError(
                f"{len(found)} slides have a title like {text!r}: {which}. Give the number"
                if found
                else f"no slide has a title like {text!r}. Give the number"
            )
        n = found[0]
    if at is not None and not 1 <= at <= stage.step_count(n):
        raise ValueError(f"slide {n} has {stage.step_count(n)} steps, so there is no step {at}")
    return n, at


def stage_events(
    step: Step, stage: Stage, sentence_ms: float | None = None, folder: str = ""
) -> list[dict[str, Any]]:
    """Turn one stage step into the events sent to browsers. `folder` is the lesson's
    own folder, where a file named without one is looked for."""
    showing = stage.showing()
    if step.area and showing and "html" in showing:
        # On a designed slide: in one of its areas, beside one of its parts, or (`@slide`)
        # on a note laid over its corner.
        known = {*showing["areas"], *showing.get("parts", []), "slide"}
        if step.area not in known:
            parts = ", ".join(showing.get("parts", [])) or "none"
            raise ValueError(f"this slide has no part called {step.area!r} (its parts: {parts})")
    if step.verb == "step":
        if showing is None:
            raise ValueError("there is no slide to step through")
        at, last = stage.step_at(stage.slide), stage.step_count(stage.slide)
        visible = stage.slide in stage.visible_slides()
        if step.text == "replay":
            # Nothing comes before the first step, so there is no change to show.
            if at <= 1:
                return []
            return [
                {"type": "slides.step", "at": at, "replay": True},
                *_step_sound(showing, at, visible),
            ]
        if step.text.isdecimal() and not 1 <= int(step.text) <= last:
            # Not the nearest step there is: that could be an answer, shown by mistake.
            raise ValueError(
                f"slide {stage.slide} has {last} step{'s' if last != 1 else ''}, "
                f"so there is no step {step.text}"
            )
        if (step.text == "next" and at >= last) or (step.text == "back" and at <= 1):
            raise ValueError(
                f"slide {stage.slide} is at step {at} of {last}, so there is no step {step.text}"
            )
        to = {"next": at + 1, "back": at - 1}.get(step.text) or int(step.text)
        return [
            {"type": "slides.step", "at": to},
            *_step_sound(showing, to, forward=visible and to > at),
        ]
    if step.verb == "video":
        ref = video_ref(step.text, folder)
        if ref is None:
            raise ValueError(f"not a video that can be shown: {step.text!r}")
        return [{"type": "video.load", "src": ref.to_json(), "position": ref.start}]
    if step.verb == "play":
        out: list[dict[str, Any]] = []
        src = stage.video_in_view()
        if src is None:
            raise ValueError("there is no video to play")
        position = stage.video_position()
        if src != stage.video["src"]:
            # The video on the slide showing: it becomes the one video.
            out.append({"type": "video.load", "src": src, "position": 0})
            position = 0.0
        if step.start >= 0:
            position = step.start
        # With no time to watch it, the lecturer goes on talking, so it is turned down.
        out.append({"type": "video.play", "position": position, "quiet": step.seconds <= 0})
        return out
    if step.verb == "sound":
        if step.text == "off":
            return [{"type": "sound.stop"}] if stage.sound["src"] else []
        src = sound_file(step.text, folder)
        if src is None:
            raise ValueError(f"not a sound file that can be played: {step.text!r}")
        return [{"type": "sound.play", "src": src}]
    if step.verb == "stop":
        if stage.video["src"] is None or not stage.video["playing"]:
            return []
        return [{"type": "video.stop", "position": stage.video_position()}]
    if step.verb in PICTURE_VERBS:
        return [
            {
                "type": "slides.write",
                "id": step.id,
                "area": step.area,
                **picture_event(step, folder),
                "reveal_ms": 400,
            }
        ]
    if step.verb in FIGURE_VERBS:
        return [
            {
                "type": "slides.write",
                "id": step.id,
                "kind": step.verb,
                "content": step.text,
                "area": step.area,
                "figure": step.figure,
                "reveal_ms": 700,
            }
        ]
    if step.verb == "erase":
        return [{"type": "slides.erase", "id": step.id}]
    if step.verb == "newslide":
        return [{"type": "slides.add", "slide": {"title": step.text}}]
    if step.verb == "show":
        return _show_with_sound(
            stage,
            {"type": "stage.show", "rows": [[dict(pane) for pane in row] for row in step.rows]},
        )
    if step.verb == "slides":
        return _show_with_sound(stage, {"type": "slides.load", "deck": load_deck(step.text)})
    if step.verb == "slide":
        n, at = slide_place(step.text, stage)
        out = _show_with_sound(stage, {"type": "slides.go", "n": n})
        if at is not None and at != stage.step_at(n):
            # In the same message as the move, so a browser never draws the slide at
            # the step it was left on first.
            slide = stage.deck["slides"][n - 1] if stage.deck else None
            out.append({"type": "slides.step", "at": at})
            out.extend(_step_sound(slide, at, forward=at > stage.step_at(n)))
        return out
    if step.verb == "point":
        _named(showing, step.part, "point at")
        return [{"type": "slides.point", "name": step.part}]
    if step.verb in ("write", "note"):
        return [
            {
                "type": "slides.write",
                "id": step.id,
                "kind": "math" if step.verb == "write" else "text",
                "content": step.text,
                "area": step.area,
                "reveal_ms": reveal_ms(step.text, sentence_ms),
            }
        ]
    if step.verb == "mark":
        ev: dict[str, Any] = {"type": "slides.mark", "style": step.style}
        if step.id == "slide":
            if step.part:
                if step.style != "clear":
                    _named(showing, step.part, "mark")
                ev["name"] = step.part
        else:
            ev["id"] = step.id
            if step.part:
                ev["part"] = step.part
        return [ev]
    raise ValueError(f"not a stage step: {step.verb}")
