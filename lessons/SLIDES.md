# Making slides for a live AI teacher

How to make a deck that a live AI teacher teaches well from. It is written for whoever
makes slides, person or model. How a deck file is written is in `README.md` beside
this file; how to make one, step by step, and check it, is in
`.claude/skills/make-slides/SKILL.md`.

The approach: function first. Every word, shape, colour and movement on a slide has a
job, and the slide is judged by whether it does that job. The look comes after that,
as a quiet house style laid over a slide that already works.

## What a slide is for

A class here already has a voice and a caption of every sentence. Words on a slide are
a third copy of them. A slide earns its place by showing what speech cannot:

- **A shape:** a graph, a map, a thing cut through, how parts are arranged.
- **A change:** a curve that moves, a quantity that grows, before and after.
- **Two things side by side**, to compare.
- **What the class must keep in view while it works:** the question, its numbers,
  the table to read from.
- **A new term**, written once, as it is said.

If none of these is happening, the slide is not needed. The teacher can stay on the
last one, or use the board.

## The class it is shown in

- **The voice leads, and the slide follows it.** The teacher changes slide and step
  at the words that are about them (`[step: 3]` inside a sentence). A step should be
  something the teacher can introduce in a sentence or two.
- **Predict, then show.** The lessons here ask before they tell. A step that shows an
  answer comes after the step that asks the question, and the asking step gives
  nothing away: no answer in small print, no gap shaped like the answer, no arrow
  already pointing the right way.
- **Not always in order.** The teacher may go to any slide or step from any other,
  come back later, or skip one. Each step must make sense on its own, however it was
  reached. A slide whose steps are states with no order (three prices to try, three
  cases) is fine. Say so in its `about:` line.
- **About three people,** sometimes one, sometimes ten. They are watching, not
  clicking. Nothing on a slide can be pressed.
- **Watched on any screen, often a phone.** A slide is drawn in each student's
  browser, as a small web page that fills the space the class gives it: the whole stage,
  or half of it beside the board. On a phone it is a fraction of its full size. It is
  never scrolled and never zoomed.

## The canvas

- **Two shapes: 1280 by 720, and 640 by 720.** The first is the slide alone on the
  stage; the second is the slide beside the board. A slide must work in both: size
  things in `vw` and `vh`, and rearrange for the narrow one where it needs it
  (`@media (max-aspect-ratio: 1/1)`: put things one above the other, drop what is only
  nice to have). A drawing should keep its proportions and fit, not be stretched.
- **Text no smaller than 28 px at 1280 wide (2.2vw).** Labels on a diagram may go to
  22 px (1.7vw). On a phone, 28 px becomes about 9 px: that is the floor for reading
  without effort. Main words should be larger, 40 px (3.1vw) and up. In the narrow
  shape, keep text at least as large in pixels as it is in the wide one.
- **Margins of at least 5% on every side.** Nothing important within 4% of an edge:
  captions and the class page's own controls can sit there.

## Words

- **As few as do the job.** Labels, numbers, the question being worked on, a term
  being introduced. Not sentences the teacher will say. Ten to fifteen words on screen
  at a step is a lot. No paragraphs.
- **No title, by default.** A title earns its place only when it tells a student
  something they need: the question the slide answers, or where the class is. No
  subtitles, kicker lines or explanatory captions. Models making slides love them;
  leave them out.
- **Write words as they are said.** If the teacher says "four hundred cones", the
  slide says "400 cones", not "4 × 10²".
- **Numbers line up** (`font-variant-numeric: tabular-nums`), and units are written.

## Look

A modernist skeleton with a contemporary skin. The skeleton is function: a clear
grid, one thing to look at per step, size and placement saying what matters, nothing
that does no job. The skin is a quiet, warm, current look laid over that, the same in
every lesson, so that the school looks like one place and its slides look made with
care. What follows is our taste and a template to start from, not a set of laws: the
person making a deck knows its lesson, and the lesson decides. Depart from it where the
content asks, and know why.

**White, and warm rather than cold.** White slides with near-black ink. Not cream or
beige, which reads as a generated default the moment anyone sees it, and not
blue-grey panels, which read as dry and official. Warmth comes from the accent
colours, not the background.

**Inter, in two weights, by default.** The class's slide frame provides Inter to every
designed slide, on every device: `font-family: Inter, system-ui, sans-serif`. Regular
for words, semibold or bold for the one thing that must stand out. Few sizes, each
with a job. No serif display faces.

**Bring what you use.** A slide is seen on phones, tablets and laptops of every kind,
so it never relies on a font or anything else being installed there. Another font is
fine where the content asks for it (code wants a monospace, a language may want its
own script): put the font file in the lesson's folder and load it with `@font-face`
from `/lesson-files/<course>/<file>`, or carry it in the slide as a `data:` address.
Pictures, icons and fonts may be downloaded while the deck is made, from wherever is
right for them; keep them in the lesson's folder and note where each came from and its
licence. What a slide cannot do is fetch anything from the web while a class is on:
everything it shows is in the lesson.

**The house palette.** Colour encodes; it does not decorate. Within a lesson (and a
course), one colour means one kind of thing on every slide: if demand is vermilion on
slide 2, it is vermilion on slide 6.

| Name | Colour | For |
|---|---|---|
| ink | `#111111` | words, and the lines that matter |
| ink 2 | `#4a4d55` | labels and secondary words |
| grey | `#8d939e` | axes, what was there before, what is not the point |
| rule | `#c9ccd3` | grid lines, dividers, outlines of things in the background |
| faint | `#eceef2` | the lightest fill: a tube, an area, a panel when one is needed |
| object | `#5b616b` | a physical thing that is not the subject's colour (iron, a box) |
| vermilion | `#c2410c` | the first kind of thing to tell apart |
| teal | `#0f766e` | the second |
| violet | `#7c3aed` | the third, or what the teacher is pointing out (a gap, a change) |
| vermilion tint | `#fbe3d6` | a filled area of the vermilion thing |
| teal tint | `#d6ece8` | a filled area of the teal thing |
| violet tint | `#ebe2fd` | a filled area of the violet thing |

Two or three accents are usually enough; a slide that needs more is usually trying to
say too much. Every coloured thing also has a label, so nobody has to tell colours
apart. The class page draws the teacher's marks in yellow and its pointer in blue over
the slide, which is why neither is in the palette.

**What we avoid,** because it is the look of a slide nobody chose: a small coloured
line of capitals above a title, a rule under a heading, a subtitle that restates the
title, several sizes and weights and colours of text on one slide, cards and borders
round everything, gradients, glows.

**Depth, where it explains.** A diagram may be drawn with some depth: the front and
back of a coil wound round a tube, a shadow that shows what sits on what, a filled
shape rather than an outline when it is a solid thing. Use it when it makes the
structure easier to see, and only then: every realistic detail is one more thing that
can be drawn wrong, so check it as carefully as a number.

## Movement

- **Only to show a change** the teacher is describing: a curve shifting, a slug
  being pulled, a quantity growing. 0.4 to 1.6 seconds, eased.
- **Things appear** with a short fade, or not at all. They do not fly in.
- **Nothing flashes, blinks or glows.** Some people watching are sensitive to it.
  The class shows every step without movement to anyone whose device asks for less.

## For the teacher

The teacher cannot see a slide the way a student does. It is shown a picture of each
step and told the words on it, but it teaches from what the deck says about it.

- **`about:` says what the slide is for and how to use it:** what to ask, at which
  step, which step gives the answer, what to do if someone is lost. Two to five
  sentences.
- **Each `step:` says exactly what students see at that step,** concretely enough to
  answer a question about it: what is where, its colour, its label, what moved.
  "The demand curve (vermilion, sloping down) slides right; a dotted grey line stays
  where it was." Students do ask which line is which colour.
- **Name everything the teacher may point at,** with `data-part="name"` in the slide,
  and a `part:` line in the deck saying what it is. Name it what it is (`demand`,
  `song`, `price4`), not where it is (`left-box`). If a student might ask "where is
  Song?", Song needs a name, or the teacher cannot point at it.
- **Name the slide in the teaching notes too,** at the moment it is used ("On slide 2,
  ask at step 1 and show step 2 after they answer"). The teacher follows the notes more
  closely than the deck: a slide only the deck mentions may never be shown.
- **Order the deck as the class usually goes.** Put slides for "only if needed" after
  the rest, with an `about:` line that starts "EXTRA. Only if ..." and says when.

## True

- **The drawing is as true as the words.** A graph is drawn from its numbers, by
  computing where things go, not by eye. A curve, a point and the number in the label
  must agree, and so must the slide and the teaching notes.
- **Simplified is fine; wrong is not.** If a drawing is not to scale, or leaves
  something out, the `part:` or `about:` line says so.

## Before a deck is used

Look at every step, in both shapes and as small as a phone shows it. Then teach a few
minutes of the lesson in the simulator and read what the teacher did. The skill in
`.claude/skills/make-slides/` has the steps and the tools for both.
