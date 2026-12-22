# Lessons

Your lessons go here. There is one example, `example/cone`: a short class that can be
read from its script or taught live.

    lessons/<course>/<lesson>.seg        the script (format: agent/src/lecturer/script/steps.py and lesson.py)
    lessons/<course>/<lesson>.notes.md   teaching notes for the live teacher (optional)
                                         or, with a header and no script beside them, the
                                         whole lesson, taught live only (lesson.py)
    lessons/<course>/<deck>.deck         slides (format: agent/src/lecturer/script/deck.py)
    lessons/<course>/<file>              pictures and videos the script or slides use
    lessons/schedule.json                the classes this server runs (shape: `Session` in web/lib/schedule.ts)

`<course>` is only a folder name, to keep a subject's lessons together.

On a real server, a class can be joined only if `schedule.json` has it, from ten
minutes before it starts to fifteen after it ends, at `/class/<its id>`. The schedule is
not shown to anyone: give each class's link to the people who should come. In
development (`CH_OPEN_ROOMS=1`) any room name works, and the lesson is chosen by the
link; the development front page lists every lesson. An example `schedule.json`:

    {"sessions": [{"id": "cone-tuesday", "lesson": "example/cone", "title": "Why a cone is a third",
                   "starts": "2026-12-01T19:00:00+11:00", "minutes": 15, "live": true}]}

`live: true` has the class taught live (it needs a writer model); left out, it is read
from its script. `kind: "office-hours"` keeps the room open to the end of its time.

To check a lesson (that its script and slides read, how long it takes, that the files
it uses are there, and whether it can be taught live):

    cd agent && uv run python -m lecturer.check <course>/<lesson>

## Slides

A deck's plain lines, and its `about:` and `step:` lines, are described in
`agent/src/lecturer/script/deck.py`. A lesson loads its deck with a `slides:` step in
the script. A lesson with no script names it in its notes' header:

    slides: <course>/<deck>

A slide is changed at the words that are about it. In a script, and in what the live
teacher writes, a step in square brackets inside a `say` happens at that point in the
words:

    say: You both said more. [slide: 2.2] Here is the whole table.
    say: Buyers want four hundred [point: slide.demand] here.

`slide: 2.2` is slide 2 at its step 2; `slide: 2` is slide 2 at the step it was left
on, and a slide's title will do for its number. With a voice that gives the time of
each word, the change comes on the word; with any other, its moment is worked out
from how far through the sentence it is. (`agent/src/lecturer/script/steps.py` has the
whole format.)

### Designed slides

What makes a good slide for a live teacher is in `SLIDES.md`. How to make a deck and
check it, step by step: `dev/slides/README.md`. How your slides should look can go in a
`STYLE.md` of your own in the lessons folder, which whoever makes a deck will follow.

A slide can be designed as a whole, as an HTML file beside the deck:

    slide: The pull
    about: Ask what happens next at step 2. Step 3 is the answer.
    html: pull.html
    step: The slug outside the coil
    step: The slug stopped at the centre
    step: The slug past the centre, being pulled back

`about:` and `step:` lines are how the teacher knows how to use the slide: say what each
step changes, what it is for, and when not to go on yet. Students are never sent them.
(They are sent the slide's file, with all of its steps in it.) The teacher is also told
the words on the slide at each step, and shown a picture of the step when it changes:
both are made by drawing each step once in a headless Chrome, when the deck is first
used (`agent/src/lecturer/script/slide_pictures.py`). If Chrome is unavailable, the
teacher uses the deck descriptions. To prepare pictures for a worker without Chrome,
run `python -m lecturer.script.slide_pictures <course>/<deck>` from the agent environment
and give the worker the resulting cache through `CH_SLIDE_PICTURES`.

The file has only `<style>` and what is on the slide, such as inline SVG: no `<html>` or
`<body>`. How each step looks is written in CSS, and so is how it moves:

- `data-from="2"` on anything makes it appear at step 2, and `data-until="3"` makes it
  go after step 3.
- The page has the class `from-2` at step 2 and every step after it. So
  `.from-2 .slug { transform: translateX(300px) }`, with a `transition` on `.slug`,
  moves the slug at step 2, and back again if the teacher goes back. For one step only,
  use `[data-step="2"]`.

Each step then looks the same however it was reached: forwards, backwards, by joining
late, or by looking back.

- A slide fills its space. It must be easy to read at 1280 x 720 and at 640 x 720 (beside
  the board), so use sizes that change with the space, or
  `@media (max-aspect-ratio: 1/1)`. `SLIDES.md` says what makes a slide work in a class,
  and how big its text must be.
- Scripts do not run, and nothing is fetched from the web. Pictures are put in the file
  (`data:`), or are in the lessons folders: `<img src="/lesson-files/<course>/<file>">`.
  So are fonts (.woff2, .woff, .ttf, .otf), loaded with `@font-face` from
  `/lesson-files/<course>/<file>`. Inter is there for every slide without that.
- Nothing may flash. Students whose device asks for less movement are shown each step
  without it.
- Name the parts the teacher may want to talk about with `data-part="<name>"`
  (one plain word): `<g class="slug" data-part="slug">`. The teacher can mark a part
  (`mark: box slide.slug`), point at it (`point: slide.slug`), and write beside it
  (`note n @slug: speeding up`). What can be seen of a part at a step is what is
  marked; a hidden part has nothing beside it. A `part:` line in the deck says what a
  part is, for the teacher only:

      part: slug: the iron slug, with the arrow under it

  The teacher can also write in an `area` the deck gives the slide, and on a small
  note in its corner (`@slide`).
- A slide can play a sound file from the lesson folder (.mp3, .m4a, .ogg, .opus,
  .wav) when the class reaches a step going forward: `sound: 3 bells.mp3` in the deck
  (`sound: bells.mp3`, with no step, is step 1: when the slide is first shown). Plain
  slides can have sounds too. The teacher can also play one at any time with `sound: bells.mp3`.
  Everyone who is there hears it once, at their own volume; someone who joins later
  does not.

`dev/checks/lessons/test/steps.deck` is a small example. To look through a deck by hand,
with no class and no model, open `/slides/<course>/<deck>` in development. The
development front page has a link to each one.

To keep lessons somewhere else, set `CH_LESSONS_DIR` (one folder, or several separated by
`:`, `;` on Windows, searched in order) for both the lecturer and the web
app.

The short test lessons that the checks use are in `dev/checks/lessons/`.
