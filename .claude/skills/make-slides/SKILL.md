---
name: make-slides
description: Make or improve the slide deck for a lesson taught by the live AI teacher, then check it by looking at every step and by teaching a few minutes of the class in the simulator. Use when asked to make slides, a deck, or designed slides for a lesson in lessons/, or to improve an existing deck.
---

# Making a deck for a lesson

A deck is made in five passes: understand the lesson, plan the deck, make the slides,
look at them, and watch the teacher teach with them. Do them in order. Expect to go
round the last three more than once.

Read these first, all of them:

- `lessons/SLIDES.md`: what a slide is for in this class, and how it should look. Every
  rule there applies; this file does not repeat them.
- `lessons/README.md`, the section on slides: how a deck file and a designed slide are
  written (`about:`, `step:`, `part:`, `html:`, `data-from`, `.from-N`, `data-part`).
- The lesson's teaching notes (`<lesson>.notes.md`) and script, if it has one.

The commands below are run from `agent/`, with the lecturer's settings in
`agent/.env.local` (a writer model, and `CH_CHROME` if Chrome is not on the PATH). Set
`CH_LESSONS_DIR` if the lesson is not in `lessons/`.

## 1. Understand the lesson

From the notes, write down for yourself, briefly:

- The aim: the few things a student should be able to say or do by the end.
- The path: the parts, in order, and what happens in each: what is explained, what is
  asked, what is worked out.
- Every prediction and check the notes ask for, with its answer.
- What students may get wrong, and what the notes say to do then.

## 2. Plan the deck

Go through the path and, for each moment, ask what a slide could show that the voice
cannot (`SLIDES.md`, "What a slide is for"). Most moments need nothing new: the teacher
stays on a slide while it talks, or uses the board.

Then write the deck file itself, before any HTML. It is the plan:

- One `slide:` for each idea that needs to be seen, in the order of the path. Several
  steps on one drawing beat several slides of the same drawing.
- For each slide an `about:` line: what it is for, what to ask and at which step, which
  step gives the answer, what to do if someone is lost.
- A `step:` line for each step, saying exactly what is on the slide then (what is where,
  its colour, its label). A question gets a step of its own; its answer is the next
  step.
- A `part:` line for everything the teacher may point at or mark, or a student ask
  about.
- Slides that are only for some classes (a question that may come up, a student who is
  lost, a class that is quick) go at the end, each with an `about:` that starts
  "EXTRA. Only if ...".

Read it back as the teacher would, with only the deck and the notes. If you could not
teach from it, fix it now.

Make the notes and the deck agree: the notes' header names the deck
(`slides: <course>/<deck>`), and anything in the notes that says "no slides", or points
at pictures that slides now replace, is changed. Give the notes a short section "The
slides": a table of slide number, what it shows, and when in the class it is used.

Then, in the notes' own account of each part, name the slide and step at the moment it
belongs, at the start of the bullet: "On slide 2 (ask at its step 1, show step 2
after they answer): ...". The teacher follows the notes more closely than the deck: a
slide that only the deck mentions may never be shown.

The deck's lines may change once the slides are drawn (where things end up comes from
the drawing). That is expected: the plan is written first so that the slides have
one, not because it is final.

## 3. Make the slides

One HTML file for each slide, beside the deck. Start from the house style below, so
that the deck looks like the school's other decks. It is a template: change it where the
lesson asks for something else, and keep a colour's meaning the same on every slide.

- Draw from numbers. Where a slide has a graph, a scale or anything measured, work out
  the coordinates with a short script (the drawing must agree with its labels and with
  the notes) and write the SVG from it. Keep the script beside the lesson, so the
  slides can be made again.
- Make each slide work in both of its shapes: 1280 by 720 (alone on the stage) and 640
  by 720 (beside the board). Size things in `vw` and `vh`, and rearrange for the narrow
  shape with `@media (max-aspect-ratio: 1/1)`: stack what sat side by side, give a
  drawing the width, and drop what is only nice to have. A drawing can be one SVG
  with a `viewBox` in the slide's own pixels; in the narrow shape it needs a layout
  of its own, not the wide one shrunk to half (its text would be too small).
- Inter comes with the slide. Any other font, picture or icon the slide uses goes in
  the lesson's folder (download it now if it is right for the lesson, and note where
  it came from and its licence) or inside the file: a slide cannot fetch from the web.
- Write each step's change in CSS: `data-from="2"`, `data-until="3"`, `.from-2 .thing`.
  Check that every step looks right on its own, since the teacher may jump to it.
- Name parts with `data-part`, as the deck's `part:` lines say. One element for each
  name: to name several things as one part, put them in a `<g>` and name that.
- A script that draws the slides can be kept in the lesson's folder: only pictures,
  videos, sounds and slides are served from there.

```html
<style>
/* House style: a template, to start from (SLIDES.md, "Look"). */
:root {
  --ink: #111; --ink-2: #4a4d55; --grey: #8d939e; --rule: #c9ccd3; --faint: #eceef2;
  --object: #5b616b; --paper: #fff;
  --c1: #c2410c; --c2: #0f766e; --c3: #7c3aed;            /* vermilion, teal, violet */
  --c1-tint: #fbe3d6; --c2-tint: #d6ece8; --c3-tint: #ebe2fd;
  --sans: Inter, system-ui, sans-serif;     /* Inter comes with the frame; others: bring them */
}
html, body { background: var(--paper); color: var(--ink); }
body { font: 400 3.1vw/1.25 var(--sans); font-variant-numeric: tabular-nums; }
.slide { position: absolute; inset: 0; padding: 6vh 5vw; display: grid; }
.big   { font-size: 4.4vw; font-weight: 650; line-height: 1.1; }
.label { font-size: 2.2vw; color: var(--ink-2); }   /* 28 px at full size: the floor */
svg text { font-family: var(--sans); }
</style>
<div class="slide">...</div>
```

## 4. Look at every step

```
cd agent && uv run python -m lecturer.check <course>/<lesson>
cd agent && uv run python ../dev/slides/look.py <course>/<deck>
```

The first checks that the deck and the notes read. The second draws every step, checks
what can be checked (text too small for a phone, cut off, overlapping other text, the
class page's mark colours used, parts with no description; not a label lying across a
line, which you must look for), and writes pictures to
`generated/look/<course>-<deck>/`.

Then look at the pictures yourself: every `slide-<n>.png` (the wide shape),
`narrow-<n>.png` (beside the board) and `phone-<n>.png` (the wide shape at phone
size). Ask of each step:

- What does a student look at first? Is it what the teacher will be talking about?
- Can it be read on the phone picture without effort?
- Is anything there that does no job? A title, a caption, a sentence the teacher will
  say? Take it out.
- Does a step that asks give the answer away?
- Is the drawing true to its numbers?

Fix, and look again, until the report is clean and every step passes these questions.

## 5. Watch the teacher teach with it

Teach a few minutes of the class in the simulator: the parts that use the slides, not
the whole lesson. Write a scenario (the format is at the top of `dev/eval/sim_class.py`)
with two or three students, described as real people at this lesson's level, and one or
two students asking about something on a slide (an event with `"when": {"slide": n,
"step": k, "after": 5}`). Do not say in it what you are testing.

A stretch that starts part-way (`start_at`) is given the time its parts take, unless
the scenario says `minutes`. Pretend students are shown the words on a slide, not the
picture: a pretend student misreading a graph says nothing about the graph. Students
described in `personas` are played by the model `CH_STUDENTS` names.

```json
{"lesson": "<course>/<lesson>", "start_at": "2", "stop_at": 330, "students": 3,
 "personas": {"s1": "...", "s2": "...", "s3": "..."},
 "events": [{"when": {"slide": 4, "step": 2, "after": 5},
             "chat": ["s2", "which line is the old one?"]}]}
```

```
cd agent && uv run python ../dev/eval/sim_class.py <scenario.json> --speed 3
```

A stretch of five minutes takes about two minutes and costs a few cents. Read the whole
transcript (in `logs/sims/`). It shows each slide and step as it is first shown, and
where in a sentence a step happens (`⟦step: 2⟧`). Look for:

- A slide or step that comes before the words about it, or long after them.
- An answer shown before its question was asked and answered.
- A slide the path needs that the teacher skipped, or an extra it used for no reason.
- A wrong answer to a student's question about a slide: the deck's `step:` or `part:`
  lines did not say enough.
- "could not be read" or "was not done": a step the teacher tried that the deck does
  not allow.

When the teacher does something unwanted, change the deck first: the `about:` and
`step:` lines it teaches from, the order of steps, what a step shows. Do not try to
change the teacher's instructions from here. If it keeps happening with a well-written
deck, say so in your report: the tool may need to change.

Then teach the stretch once more and read it again.

## 6. Report

Say what you made, in a few lines: the slides, and what each is for. Then what you
checked and what you saw the teacher do. End with anything left undone or doubtful:
a slide you are not sure about, a fact you could not check, something the teacher kept
doing that the deck could not fix.
