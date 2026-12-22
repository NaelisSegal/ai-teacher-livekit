'use client';

import * as React from 'react';
import { MemoLine, renderMath } from './BoardView';
import { type Box, DesignedSlide } from './DesignedSlide';
import type { InkLine, MarkStyle, Slide, SlideItem, StageState, VideoState } from './types';
import { VideoView } from './VideoView';

function Item({ item, mark, video }: { item: SlideItem; mark?: MarkStyle; video: VideoState }) {
  const html = React.useMemo(
    () => (item.kind === 'math' ? renderMath(item.content) : null),
    [item.kind, item.content],
  );
  if (item.kind === 'image') {
    // Pictures come from the lesson's own folder, through /lesson-files.
    return (
      <div className="ch-slide-image">
        {/* Its size is not known ahead, which next/image needs. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={`/lesson-files/${item.content}`} alt="" />
      </div>
    );
  }
  if (item.kind === 'video') {
    return item.video ? (
      <div className="ch-slide-video">
        <VideoView src={item.video} video={video} />
      </div>
    ) : null;
  }
  const className = `ch-slide-item ch-slide-${item.kind}`;
  return html !== null ? (
    <div className={className} data-mark={mark} dangerouslySetInnerHTML={{ __html: html }} />
  ) : (
    <div className={className} data-mark={mark}>
      {item.content}
    </div>
  );
}

/** The name of the area that is the slide's own body: `note id @slide: ...`. */
const BODY = 'slide';

/** A line the lecturer added to a slide's body. A note that begins `- ` is a bullet. */
function Added({ line }: { line: InkLine }) {
  const bullet = line.kind === 'text' && /^-\s+/.test(line.content);
  if (!bullet) return <MemoLine line={line} />;
  return (
    <div
      className={`ch-slide-item ch-slide-bullet${line.revealMs ? ' ch-reveal' : ''}`}
      style={line.revealMs ? { animationDuration: `${line.revealMs}ms` } : undefined}
      data-mark={line.marks['']}
    >
      {line.content.replace(/^-\s+/, '')}
    </div>
  );
}

const at = ([x, y, w, h]: Box): React.CSSProperties => ({
  left: `${x * 100}%`,
  top: `${y * 100}%`,
  width: `${w * 100}%`,
  height: `${h * 100}%`,
});

/** Where lines written beside a part go: under it, or above it if it is low down. */
function beside([x, y, w, h]: Box): React.CSSProperties {
  const left = `${Math.min(Math.max(x, 0.01), 0.6) * 100}%`;
  const width = `${Math.min(39, Math.max(26, w * 100))}%`;
  return y + h < 0.72
    ? { left, top: `calc(${(y + h) * 100}% + 0.8cqh)`, width }
    : { left, bottom: `calc(${(1 - y) * 100}% + 0.8cqh)`, width };
}

/**
 * A designed slide, and what the lecturer has done to it: written in its areas or beside
 * its parts, marked them, pointed at one. Its frame tells us where its parts are.
 */
function Designed({
  stage,
  number,
  slide,
  step,
  plays,
  still,
}: {
  stage: StageState;
  number: number;
  slide: Slide;
  step: number;
  plays: number;
  still: boolean;
}) {
  const [boxes, setBoxes] = React.useState<Record<string, Box>>({});
  const marks = stage.marks[number] ?? {};
  const ink = stage.ink[number] ?? [];
  const pointer = still ? '' : (stage.pointer[number] ?? '');
  const dim = Object.keys(boxes).filter((name) => marks[name] === 'dim');
  // Lines for an area or part that is not on the slide at this step go in the note in
  // its corner, with those written `@slide`, so that nothing written is lost.
  const boxFor = (name: string): Box | undefined => {
    if (Object.prototype.hasOwnProperty.call(slide.areas, name)) return slide.areas[name];
    if (Object.prototype.hasOwnProperty.call(boxes, name)) return boxes[name];
  };
  const notes = ink.filter((line) => !boxFor(line.area));
  const pointed = pointer ? boxFor(pointer) : undefined;

  return (
    <div className="ch-slides ch-slides-designed" aria-label="Slides">
      <DesignedSlide
        file={slide.html ?? ''}
        title={slide.title}
        step={step}
        plays={plays}
        still={still}
        dim={dim}
        onParts={setBoxes}
      />
      {Object.entries(slide.areas).map(([name, box]) => (
        <div key={name} className="ch-slide-area" data-mark={marks[name]} style={at(box)}>
          {ink
            .filter((line) => line.area === name)
            .map((line) => (
              <MemoLine key={line.id} line={line} />
            ))}
        </div>
      ))}
      {Object.entries(boxes).map(([name, box]) => {
        const mark = marks[name] && marks[name] !== 'dim' ? marks[name] : undefined;
        const lines = ink.filter((line) => line.area === name);
        return (
          <React.Fragment key={name}>
            {mark ? <div className="ch-slide-part" data-mark={mark} style={at(box)} /> : null}
            {lines.length > 0 ? (
              <div className="ch-slide-callout" style={beside(box)}>
                {lines.map((line) => (
                  <MemoLine key={line.id} line={line} />
                ))}
              </div>
            ) : null}
          </React.Fragment>
        );
      })}
      {pointed ? (
        <div
          className="ch-slide-pointer"
          data-side={pointed[0] < 0.05 ? 'right' : undefined}
          style={{
            left: `${(pointed[0] < 0.05 ? pointed[0] + pointed[2] : pointed[0]) * 100}%`,
            top: `${(pointed[1] + pointed[3] / 2) * 100}%`,
          }}
          aria-hidden
        />
      ) : null}
      {notes.length > 0 ? (
        <div className="ch-slide-notes">
          {notes.map((line) => (
            <MemoLine key={line.id} line={line} />
          ))}
        </div>
      ) : null}
    </div>
  );
}

/** The slide showing now, with whatever the lecturer has marked and written on it. */
export function SlidesView({
  stage,
  slide: fixed,
  step: fixedStep,
}: {
  stage: StageState;
  slide?: number;
  /** A student is reading this step for themselves: it does not move with the class. */
  step?: number;
}) {
  // A pane may be fixed to one slide. Otherwise it shows the current one.
  const number = fixed ?? stage.slide;
  const slide = stage.deck?.slides[number - 1];
  if (!stage.deck || !slide) {
    return <div className="ch-pane-empty">No slides are showing yet.</div>;
  }
  const step = fixedStep ?? stage.steps[number]?.at ?? 1;
  if (slide.html) {
    return (
      <Designed
        key={`${stage.deck.id}:${number}`}
        stage={stage}
        number={number}
        slide={slide}
        step={step}
        plays={fixedStep ? 0 : (stage.steps[number]?.plays ?? 0)}
        still={fixedStep !== undefined}
      />
    );
  }
  const marks = stage.marks[number] ?? {};
  const ink = stage.ink[number] ?? [];
  const pointer = fixedStep === undefined ? (stage.pointer[number] ?? '') : '';
  // What the lecturer added to the slide's own body sits under what it had. What was
  // written for an area the slide does not have is shown at the bottom.
  const added = ink.filter((line) => line.area === BODY);
  const loose = ink.filter((line) => line.area !== BODY && !(line.area in slide.areas));

  const seen = (item: SlideItem) => item.kind === 'image' || item.kind === 'video';
  const shown = slide.items.some(seen);
  const words = added.length > 0 || slide.items.some((item) => !seen(item));
  // Something that has not come yet keeps its place, so nothing moves when it does.
  const place = (item: SlideItem, i: number) => (
    <div
      key={i}
      className={`ch-slide-step${item.name && item.name === pointer ? ' ch-pointed' : ''}`}
      data-later={(item.step ?? 1) > step ? '' : undefined}
    >
      {item.kind === 'video' && (item.step ?? 1) > step ? null : (
        <Item
          item={item}
          mark={item.name ? marks[item.name] : undefined}
          video={fixedStep === undefined ? stage.video : { ...stage.video, playing: false }}
        />
      )}
    </div>
  );

  return (
    <div className="ch-slides" aria-label="Slides">
      <div className="ch-slide">
        <div className="ch-slide-inner" key={`${stage.deck.id}:${number}`}>
          <h2 className="ch-slide-title">{slide.title}</h2>
          {/* Pictures have their own side of the slide, so that however much is
              added beside them, they stay the size they are. */}
          <div className="ch-slide-body" data-split={words && shown ? '' : undefined}>
            {words ? (
              <div className="ch-slide-words">
                {slide.items.map((item, i) => (seen(item) ? null : place(item, i)))}
                {added.map((line) => (
                  <Added key={line.id} line={line} />
                ))}
              </div>
            ) : null}
            {shown ? (
              <div className="ch-slide-shown">
                {slide.items.map((item, i) => (seen(item) ? place(item, i) : null))}
              </div>
            ) : null}
          </div>
          {Object.entries(slide.areas).map(([name, [x, y, w, h]]) => (
            <div
              key={name}
              className={`ch-slide-area${name === pointer ? ' ch-pointed' : ''}`}
              data-mark={marks[name]}
              style={{
                left: `${x * 100}%`,
                top: `${y * 100}%`,
                width: `${w * 100}%`,
                height: `${h * 100}%`,
              }}
            >
              {ink
                .filter((line) => line.area === name)
                .map((line) => (
                  <MemoLine key={line.id} line={line} />
                ))}
            </div>
          ))}
          {loose.length > 0 ? (
            <div className="ch-slide-loose">
              {loose.map((line) => (
                <MemoLine key={line.id} line={line} />
              ))}
            </div>
          ) : null}
        </div>
      </div>
      <div className="ch-slide-count">
        {number} / {stage.deck.slides.length}
      </div>
    </div>
  );
}
