"""What the teacher sees of a designed slide: a picture of each step, the words that
can be read on it, and where its parts are.

Students' browsers draw a designed slide themselves; the teacher model never gets a
browser. So each step of each designed slide is drawn once, in a headless Chrome, as
the students' frame draws it (the same script and style, from
`web/lib/slideFrame.ts`), and kept. The teacher is shown the picture of the step the
class is looking at, and told the words on it and the names of its parts.

Pictures are made when a deck is first loaded in a class, in the background, and
kept on disk (CH_SLIDE_PICTURES, or a folder in the system's temporary folder) under
a key made from everything that goes into them. To make them beforehand:

    python -m lecturer.script.slide_pictures <course>/<deck>

The slide uses the classroom frame script. Lesson images are embedded, and network
and file requests are blocked.
What is not in a picture: what the teacher wrote on the slide, marks and the pointer
(the teacher is told those in words), and a video on a slide.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from .deck import load_deck
from .lesson import lesson_dirs, lesson_file
from .media import picture_file

FRAME = Path(__file__).resolve().parents[4] / "web" / "lib" / "slideFrame.ts"
FONTS = FRAME.parents[1] / "fonts"
WIDTH, HEIGHT, SCALE = 1280, 720, 0.8  # pictures of 1024 x 576
VERSION = "2"  # 2: drawn in the house font

# The words a student can read, in page order, and the parts that can be seen.
LOOK = """(() => {
  const W = innerWidth, H = innerHeight;
  const seen = (e) => {
    for (let x = e; x && x.nodeType === 1; x = x.parentElement) {
      const s = getComputedStyle(x);
      if (s.display === 'none' || s.visibility === 'hidden' || +s.opacity < 0.15) return false;
    }
    return true;
  };
  const words = [];
  let last = null;
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const t = walk.currentNode, text = t.textContent.replace(/\\s+/g, ' ').trim();
    const el = t.parentElement;
    if (!text || !el || ['SCRIPT', 'STYLE'].includes(el.tagName.toUpperCase()) || !seen(el)) continue;
    const r = document.createRange();
    r.selectNodeContents(t);
    const box = r.getBoundingClientRect();
    if (!box.width || box.right < 0 || box.bottom < 0 || box.left > W || box.top > H) continue;
    const block = el.closest('p,li,h1,h2,h3,div,figcaption,text,td,th,blockquote') || el;
    if (block === last) words[words.length - 1] += (/^[.,;:!?)\\u2019\\u201d]/.test(text) ? '' : ' ') + text;
    else words.push(text);
    last = block;
  }
  return { words, parts: window.slidePartBoxes() };
})()"""


class PictureError(RuntimeError):
    pass


def _frame() -> tuple[str, str]:
    """The script and style the class's frame puts round a slide."""
    try:
        source = FRAME.read_text(encoding="utf-8")
    except OSError as e:
        raise PictureError(f"cannot read {FRAME}: {e}") from None
    most = re.search(r"MOST_STEPS = (\d+)", source)
    script = re.search(r"const SCRIPT = `(.*?)`;", source, re.DOTALL)
    style = re.search(r"const STYLE = `(.*?)`;", source, re.DOTALL)
    if not (most and script and style):
        raise PictureError(f"{FRAME} is not as expected")
    # As a template literal gives it: only `${MOST_STEPS}` and doubled backslashes.
    text = script[1].replace("${MOST_STEPS}", most[1]).replace("\\\\", "\\")
    return text, _fonts_inside(style[1])


def _fonts_inside(style: str) -> str:
    """The frame's style with its fonts carried in it, as `data:` addresses: these
    pictures are drawn with no network. (A class fetches them: `app/slide-fonts/`.)"""

    def inside(m: re.Match[str]) -> str:
        try:
            data = (FONTS / m[1]).read_bytes()
        except OSError:
            return m[0]  # drawn in the fallback font, which is close enough to see
        return f'url("data:font/woff2;base64,{base64.b64encode(data).decode()}")'

    return re.sub(r'url\("/slide-fonts/([\w.-]+)"\)', inside, style)


def _store() -> Path:
    return Path(
        os.environ.get("CH_SLIDE_PICTURES") or Path(tempfile.gettempdir()) / "ch-slide-pictures"
    )


def _page(html: str, script: str, style: str) -> str:
    """The slide as its frame has it, with its pictures read from the lesson folders."""

    def local(m: re.Match[str]) -> str:
        font = re.fullmatch(r"[a-z0-9-]+/\w[\w.-]*\.(woff2|woff|ttf|otf)", m[1], re.ASCII)
        name = m[1] if font else picture_file(m[1])
        if not name:
            return "about:blank"
        path = lesson_file(name).resolve()
        if not any(path.is_relative_to(root) for root in lesson_dirs()) or not path.is_file():
            return "about:blank"
        ext = Path(name).suffix.lower()[1:]
        subtype = {"svg": "svg+xml", "jpg": "jpeg"}.get(ext, ext)
        mime = f"font/{ext}" if font else f"image/{subtype}"
        return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"

    html = re.sub(r"/lesson-files/([a-z0-9-]+/\w[\w.-]*)", local, html, flags=re.ASCII)
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = (
        f"default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; "
        "img-src data:; font-src data:; base-uri 'none'; form-action 'none'"
    )
    return (
        '<!doctype html><html lang="en" class="jump" data-step="1"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
        f"<style>{style}</style><script>{script}</script></head><body>{html}</body></html>"
    )


class Pictures:
    """The pictures of one deck: for slide n and step k, `picture(n, k)` (PNG bytes)
    and `seen(n, k)` (the words on it, and its parts)."""

    def __init__(self, folder: Path, index: dict[str, Any]) -> None:
        self._folder = folder
        self._index = index

    def seen(self, n: int, at: int) -> dict[str, Any] | None:
        steps = self._index.get(str(n))
        return steps[at - 1] if steps and 1 <= at <= len(steps) else None

    def picture(self, n: int, at: int) -> bytes | None:
        if self.seen(n, at) is None:
            return None
        try:
            return (self._folder / f"{n}-{at}.png").read_bytes()
        except OSError:
            return None


def _prepare(name: str) -> tuple[Path, list[tuple[int, int, str]]]:
    deck = load_deck(name)
    script, style = _frame()
    # Hash the actual frame, including its lesson pictures, position in the deck and
    # step count. Moving a designed slide or replacing its diagram changes the cache.
    digest = hashlib.sha256(f"{VERSION}:{WIDTH}:{HEIGHT}:{SCALE}".encode())
    pages = []
    for n, slide in enumerate(deck["slides"], 1):
        if "html" not in slide:
            continue
        source = lesson_file(slide["html"]).resolve()
        if (
            not any(source.is_relative_to(root) for root in lesson_dirs())
            or source.stat().st_size > 5_000_000
        ):
            raise PictureError(f"slide {n} cannot be served by the classroom")
        page = _page(source.read_text(encoding="utf-8-sig"), script, style)
        count = slide.get("steps", 1)
        digest.update(f"{n}:{count}:".encode() + hashlib.sha256(page.encode()).digest())
        pages.append((n, count, page))
    folder = _store() / f"{name.replace('/', '-')}-{digest.hexdigest()[:20]}"
    return folder, pages


async def make(name: str) -> Pictures:
    """Prepare a deck without blocking the live teaching loop on reading lesson assets."""
    folder, pages = await asyncio.to_thread(_prepare, name)
    if not pages:
        return Pictures(folder, {})
    index_file = folder / "seen.json"
    if index_file.is_file():
        try:
            saved = json.loads(index_file.read_text())
            if all(
                len(saved[str(n)]) == count
                and all((folder / f"{n}-{at}.png").is_file() for at in range(1, count + 1))
                for n, count, _ in pages
            ):
                return Pictures(folder, saved)
        except (OSError, ValueError, KeyError, TypeError):
            pass  # Recover a partial cache by publishing a complete copy below.

    folder.mkdir(parents=True, exist_ok=True)
    index = {}
    # Multiple classroom workers can prepare the same deck. Publish complete files
    # with atomic replacements, and publish the index after every PNG is in place.
    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        working = Path(temporary)
        async with _Chrome() as chrome:
            for n, count, page in pages:
                await chrome.open(page)
                steps = []
                for at in range(1, count + 1):
                    await chrome.run(f"postMessage({{step: {at}, jump: true}}, '*')")
                    # Wait for our frame to acknowledge this exact step and for images
                    # and fonts to finish before capturing the pixels.
                    ready = await chrome.run(f"""(async () => {{
                        await Promise.all(Array.from(document.images, i => i.decode().catch(() => {{}})));
                        await document.fonts.ready;
                        for (let i = 0; i < 120; i++) {{
                            await new Promise(requestAnimationFrame);
                            if (document.documentElement.dataset.step === '{at}' &&
                                !document.documentElement.classList.contains('jump')) return true;
                        }}
                        return false;
                    }})()""")
                    if not ready:
                        raise PictureError(f"slide {n} did not reach step {at}")
                    looked = await chrome.run(LOOK)
                    (working / f"{n}-{at}.png").write_bytes(await chrome.shot())
                    steps.append(looked)
                index[str(n)] = steps
        for image in working.glob("*.png"):
            image.replace(folder / image.name)
        manifest = working / "seen.json"
        manifest.write_text(json.dumps(index))
        manifest.replace(index_file)
    return Pictures(folder, index)


class _Chrome:
    """A headless Chrome on a private pipe, for drawing slides. Nothing it is asked
    for over the network is fetched."""

    async def __aenter__(self) -> _Chrome:
        from ..room.screen import find_chrome, read_pipe, start_chrome

        # Resolve this before allocating a profile and pipe descriptors.
        chrome = find_chrome()
        self._stack = contextlib.AsyncExitStack()
        try:
            profile = self._stack.enter_context(tempfile.TemporaryDirectory(prefix="ch-slides-"))
            to_r, self._to = os.pipe()
            self._stack.callback(os.close, self._to)
            from_r, from_w = os.pipe()
            flags = [
                "--headless=new",
                f"--user-data-dir={profile}",
                "--hide-scrollbars",
                "--mute-audio",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-extensions",
                "--disable-background-networking",
                "about:blank",
            ]
            try:
                self._proc = await start_chrome(chrome, flags, to_r, from_w, capture_errors=False)
            except BaseException:
                os.close(from_r)
                raise
            finally:
                os.close(to_r)
                os.close(from_w)
            self._stack.push_async_callback(self._stop)
            self._replies = await read_pipe(from_r)
            self._id, self._waiting = 0, {}
            reader = asyncio.create_task(self._read())
            self._stack.callback(reader.cancel)
            await self._setup()
        except BaseException:
            await self._stack.aclose()
            raise
        return self

    async def _setup(self) -> None:
        targets = (await self._call("Target.getTargets"))["targetInfos"]
        page = next(t for t in targets if t["type"] == "page")
        attached = await self._call(
            "Target.attachToTarget", {"targetId": page["targetId"], "flatten": True}
        )
        self._session = attached["sessionId"]
        for method, params in (
            ("Page.enable", {}),
            ("Network.enable", {}),
            (
                "Network.setBlockedURLs",
                {"urls": ["file://*", "http://*", "https://*", "ws://*", "wss://*"]},
            ),
            (
                "Emulation.setDeviceMetricsOverride",
                {"width": WIDTH, "height": HEIGHT, "deviceScaleFactor": SCALE, "mobile": False},
            ),
        ):
            await self._call(method, params, page=True)

    async def __aexit__(self, *exc: object) -> None:
        await self._stack.aclose()

    async def _stop(self) -> None:
        with contextlib.suppress(ProcessLookupError):
            self._proc.kill()
        await self._proc.wait()

    async def _read(self) -> None:
        with contextlib.suppress(asyncio.IncompleteReadError, asyncio.CancelledError):
            while True:
                msg = json.loads((await self._replies.readuntil(b"\0"))[:-1])
                waiter = self._waiting.pop(msg.get("id"), None)
                if waiter is not None and not waiter.done():
                    waiter.set_result(msg)
        for waiter in self._waiting.values():
            if not waiter.done():
                waiter.set_exception(PictureError("Chrome stopped"))

    async def _call(
        self, method: str, params: dict[str, Any] | None = None, page: bool = False
    ) -> dict[str, Any]:
        self._id += 1
        msg: dict[str, Any] = {"id": self._id, "method": method, "params": params or {}}
        if page:
            msg["sessionId"] = self._session
        waiter = asyncio.get_running_loop().create_future()
        self._waiting[self._id] = waiter
        os.write(self._to, json.dumps(msg).encode() + b"\0")
        reply = await asyncio.wait_for(waiter, 20)
        if "error" in reply:
            raise PictureError(f"{method}: {reply['error'].get('message')}")
        return reply.get("result", {})

    async def open(self, page: str) -> None:
        # Use an opaque origin. Only the allowlisted, embedded lesson images can load.
        frame = await self._call("Page.navigate", {"url": "data:text/html,loading"}, page=True)
        await self._call(
            "Page.setDocumentContent", {"frameId": frame["frameId"], "html": page}, page=True
        )

    async def run(self, expression: str) -> Any:
        got = await self._call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
            page=True,
        )
        if "exceptionDetails" in got:
            raise PictureError("slide evaluation failed")
        return got.get("result", {}).get("value")

    async def shot(self) -> bytes:
        got = await self._call("Page.captureScreenshot", {"format": "png"}, page=True)
        return base64.b64decode(got["data"])


if __name__ == "__main__":
    if len(sys.argv) != 2 or not re.fullmatch(r"[a-z0-9-]+/[a-z0-9-]+", sys.argv[1]):
        sys.exit("usage: python -m lecturer.script.slide_pictures <course>/<deck>")
    made = asyncio.run(make(sys.argv[1]))
    print(made._folder)
