// Serves the pictures, videos, sounds and fonts that lessons use, from the lessons
// folders. Only those, and only from inside those folders.

import { findLessonFile } from '@/lib/lessons';
import { FONTS, PICTURES, plainParts, serveFile, SOUNDS, typeOf, VIDEOS } from '@/lib/serveFile';
import { NextRequest } from 'next/server';

export async function GET(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const parts = plainParts((await context.params).path);
  const type = parts
    ? typeOf(parts[parts.length - 1], { ...PICTURES, ...VIDEOS, ...SOUNDS, ...FONTS })
    : undefined;
  const file = parts && type ? await findLessonFile(...parts) : null;
  if (!file || !type) return new Response('Not found', { status: 404 });
  return serveFile(request, file, type);
}
