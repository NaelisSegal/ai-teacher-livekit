"""Look at every step of a deck, as students see it, and check what can be checked.

    cd agent && uv run python ../dev/slides/look.py <course>/<deck> [--out <folder>]

For each designed slide, each step is drawn in both its shapes, 1280 x 720 (alone on
the stage) and 640 x 720 (beside the board), in a headless Chrome, in the same frame
the class draws it in (`web/lib/slideFrame.ts`). Written to the
output folder (default `generated/look/<course>-<deck>/`):

    <n>-<step>.png          each step, wide
    <n>-<step>-narrow.png   each step, beside the board
    slide-<n>.png           one sheet per slide: every step, wide, side by side, small
    narrow-<n>.png          the same, beside the board
    phone-<n>.png           every step, wide, at the size a phone shows it
    report.md           what was found, also printed

What is checked, at each step (`SLIDES.md` says why):

    small text      text under 28 px at full size (labels on a drawing: under 22 px)
    cut off         text that runs past the edge of the slide
    crowded         text that overlaps other text
    marks hidden    the yellow and blue the class page draws its marks in, used on the
                    slide itself
    words           how many words can be read at the step, outside drawings (labels
                    in an SVG are counted apart, as labels)

and for the deck: parts (`data-part`) with no `part:` line, and steps used in a slide
that its deck does not describe. It needs Chrome (CH_CHROME, as the lecturer does).
What it cannot check is whether a slide is clear, true and in step with the teacher:
for that, look at the pictures, and teach a stretch of the class in the simulator.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import re
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent" / "src"))
load_dotenv(ROOT / "agent" / ".env.local")

from lecturer.script import slide_pictures as pictures  # noqa: E402
from lecturer.script.deck import _load  # noqa: E402

TEXT_PX, LABEL_PX = 28, 22
PHONE_WIDTH = 390  # a phone held upright, as CSS pixels
MARK_COLOURS = ((0xFF, 0xE5, 0x8A), (0x2F, 0x5F, 0xD0))  # the class page's marks and pointer

# Run in the page at each step: what can be seen, and how big it is.
MEASURE = """(() => {
  const W = innerWidth, H = innerHeight, out = [];
  const seen = (el) => !el.closest('.not-now') &&
    (!el.checkVisibility || el.checkVisibility({opacityProperty: true, visibilityProperty: true}));
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const node = walk.currentNode, el = node.parentElement, text = node.textContent.trim();
    if (!text || !el || ['STYLE', 'SCRIPT'].includes(el.tagName.toUpperCase()) || !seen(el)) continue;
    let px = parseFloat(getComputedStyle(el).fontSize);
    const svg = el.closest('svg');
    if (svg && el.getScreenCTM) { const m = el.getScreenCTM(); if (m) px *= Math.hypot(m.a, m.b); }
    const r = document.createRange(); r.selectNodeContents(node);
    const b = r.getBoundingClientRect();
    if (!b.width || !b.height) continue;
    // One box for each line the text is set on: a paragraph's outline is not its ink.
    const lines = [...r.getClientRects()].filter((l) => l.width > 1 && l.height > 1)
      .map((l) => [l.left, l.top, l.right, l.bottom]);
    out.push({text: text.slice(0, 60), words: text.split(/\\s+/).length, px: Math.round(px * 10) / 10,
              svg: !!svg, box: [b.left, b.top, b.right, b.bottom], lines});
  }
  const near = (c, [r, g, b]) => {
    const m = /rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?/.exec(c || '');
    return m && (m[4] === undefined || +m[4] > 0.3) &&
      Math.abs(m[1] - r) + Math.abs(m[2] - g) + Math.abs(m[3] - b) < 40;
  };
  const marks = new Set();
  for (const el of document.body.querySelectorAll('*')) {
    if (!seen(el)) continue;
    const s = getComputedStyle(el);
    for (const c of [s.color, s.backgroundColor, s.fill, s.stroke, s.borderTopColor])
      for (const [i, mark] of %MARKS%.entries()) if (near(c, mark)) marks.add(i ? 'blue' : 'yellow');
  }
  return {W, H, text: out, marks: [...marks], parts: Object.keys(window.slidePartBoxes())};
})()""".replace("%MARKS%", json.dumps([list(c) for c in MARK_COLOURS]))


def findings(seen: dict[str, Any]) -> list[str]:
    """What is wrong at one step, in words."""
    out, w, h = [], seen["W"], seen["H"]
    small = [t for t in seen["text"] if t["px"] < (LABEL_PX if t["svg"] else TEXT_PX)]
    if small:
        least = min(small, key=lambda t: t["px"])
        out.append(f'small text: {len(small)}, the smallest {least["px"]:g} px ("{least["text"]}")')
    cut = [
        t
        for t in seen["text"]
        if t["box"][0] < -1 or t["box"][1] < -1 or t["box"][2] > w + 1 or t["box"][3] > h + 1
    ]
    if cut:
        out.append("cut off: " + "; ".join(f'"{t["text"]}"' for t in cut[:4]))
    crowded = []
    texts = seen["text"]

    def overlap(p: list[float], q: list[float]) -> bool:
        x = min(p[2], q[2]) - max(p[0], q[0])
        y = min(p[3], q[3]) - max(p[1], q[1])
        smaller = min((p[2] - p[0]) * (p[3] - p[1]), (q[2] - q[0]) * (q[3] - q[1]))
        return x > 2 and y > 2 and x * y > 0.3 * smaller

    for i, a in enumerate(texts):
        for b in texts[i + 1 :]:
            if any(overlap(p, q) for p in a["lines"] for q in b["lines"]):
                crowded.append(f'"{a["text"][:24]}" and "{b["text"][:24]}"')
    if crowded:
        out.append("crowded: " + "; ".join(crowded[:3]))
    if seen["marks"]:
        out.append(f"marks hidden: the slide uses the class page's {' and '.join(seen['marks'])}")
    return out


SHAPES = {"wide": (1280, 720), "narrow": (640, 720)}  # alone on the stage; beside the board


async def size(chrome: Any, width: int, height: int, scale: float = 1) -> None:
    await chrome._call(
        "Emulation.setDeviceMetricsOverride",
        {"width": width, "height": height, "deviceScaleFactor": scale, "mobile": False},
        page=True,
    )


async def steps(chrome: Any, page: str, count: int) -> list[tuple[bytes, dict[str, Any]]]:
    """Each step of a slide in the shape the page is now: its picture, and what is seen."""
    await chrome.open(page)
    out = []
    for at in range(1, count + 1):
        await chrome.run(f"postMessage({{step: {at}, jump: true}}, '*')")
        await chrome.run(f"""(async () => {{
            await document.fonts.ready;
            for (let i = 0; i < 120; i++) {{
                await new Promise(requestAnimationFrame);
                if (document.documentElement.dataset.step === '{at}' &&
                    !document.documentElement.classList.contains('jump')) return true;
            }}
        }})()""")
        seen = await chrome.run(MEASURE)
        out.append((await chrome.shot(), seen))
    return out


async def sheet(chrome: Any, shots: list[bytes], width: int, height: int, cols: int) -> bytes:
    """Pictures side by side, `cols` to a row, each shown `width` by `height`."""
    imgs = "".join(
        f'<figure><img src="data:image/png;base64,{base64.b64encode(s).decode()}">'
        f"<figcaption>step {k}</figcaption></figure>"
        for k, s in enumerate(shots, 1)
    )
    cols = min(len(shots), cols)
    rows = -(-len(shots) // cols)
    await size(chrome, 20 + cols * (width + 10), 20 + rows * (height + 40))
    await chrome.open(
        "<!doctype html><style>body{margin:0;background:#888;font:20px system-ui}"
        f"main{{display:grid;grid-template-columns:repeat({cols},{width}px);gap:10px;padding:10px}}"
        f"figure{{margin:0}}img{{width:{width}px;height:{height}px;display:block;background:#fff}}"
        "figcaption{color:#fff;padding:2px 0}</style><main>" + imgs + "</main>"
    )
    await asyncio.sleep(0.2)
    return await chrome.shot()


async def look(name: str, folder: Path) -> str:
    pictures.SCALE = 1.0  # full size, as designed
    _, pages = await asyncio.to_thread(pictures._prepare, name)
    deck, guide = _load(name)
    folder.mkdir(parents=True, exist_ok=True)
    lines = [f"# {name}: {len(deck['slides'])} slides, {len(pages)} designed", ""]
    problems = 0
    async with pictures._Chrome() as chrome:
        for n, count, page in pages:
            told = guide[n - 1]
            seen_in: dict[str, list[tuple[bytes, dict[str, Any]]]] = {}
            for shape, (w, h) in SHAPES.items():
                await size(chrome, w, h)
                seen_in[shape] = await steps(chrome, page, count)
            lines.append(f"## Slide {n}: {deck['slides'][n - 1]['title']}")
            for at in range(1, count + 1):
                shot, seen = seen_in["wide"][at - 1]
                (folder / f"{n}-{at}.png").write_bytes(shot)
                (folder / f"{n}-{at}-narrow.png").write_bytes(seen_in["narrow"][at - 1][0])
                words = sum(t["words"] for t in seen["text"] if not t["svg"])
                labels = sum(1 for t in seen["text"] if t["svg"])
                found = findings(seen) + [
                    f"beside the board: {f}" for f in findings(seen_in["narrow"][at - 1][1])
                ]
                problems += len(found)
                lines.append(
                    f"- step {at}: {words} words, {labels} labels"
                    + ("" if found else ", nothing found")
                )
                lines += [f"  - {f}" for f in found]
            missing = sorted(set(deck["slides"][n - 1].get("parts", [])) - set(told["parts"]))
            if missing:
                problems += 1
                lines.append(f"- parts with no `part:` line: {', '.join(missing)}")
            if len(told["steps"]) not in (0, count):
                lines.append(
                    f"- the deck describes {len(told['steps'])} steps, and the slide has {count}"
                )
            lines.append("")
            wide = [s for s, _ in seen_in["wide"]]
            (folder / f"slide-{n}.png").write_bytes(await sheet(chrome, wide, 640, 360, 3))
            narrow = [s for s, _ in seen_in["narrow"]]
            (folder / f"narrow-{n}.png").write_bytes(await sheet(chrome, narrow, 320, 360, 5))
            # The wide shape, every step, at the size a phone shows it.
            phone_h = round(PHONE_WIDTH * 9 / 16)
            await size(chrome, PHONE_WIDTH, (phone_h + 8) * len(wide), 3)
            stack = "".join(
                f'<img src="data:image/png;base64,{base64.b64encode(s).decode()}">' for s in wide
            )
            await chrome.open(
                f"<!doctype html><style>body{{margin:0;background:#888}}img{{width:{PHONE_WIDTH}px;"
                f"height:{phone_h}px;display:block;margin-bottom:8px}}</style>{stack}"
            )
            await asyncio.sleep(0.2)
            (folder / f"phone-{n}.png").write_bytes(await chrome.shot())
    lines.insert(1, f"{problems} things found. Pictures in {folder}")
    report = "\n".join(lines) + "\n"
    (folder / "report.md").write_text(report, encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("deck", help="<course>/<deck>")
    parser.add_argument("--out", help="where the pictures go (default generated/look/<deck>/)")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9-]+/[a-z0-9-]+", args.deck):
        sys.exit("the deck is <course>/<deck>")
    folder = (
        Path(args.out) if args.out else ROOT / "generated" / "look" / args.deck.replace("/", "-")
    )
    print(asyncio.run(look(args.deck, folder)))


if __name__ == "__main__":
    main()
