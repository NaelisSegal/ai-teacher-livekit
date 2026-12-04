// The house font for designed slides (Inter, under the SIL Open Font License: see
// fonts/OFL.txt). A designed slide is a page with no origin of its own
// (`lib/slideFrame.ts`), so its font is fetched from another origin, and is sent with
// a header that allows that.

import { readFile } from 'node:fs/promises';
import path from 'node:path';

const FONTS = new Set(['inter-latin.woff2', 'inter-latin-ext.woff2']);

export async function GET(_request: Request, context: { params: Promise<{ file: string }> }) {
  const { file } = await context.params;
  if (!FONTS.has(file)) return new Response('Not found', { status: 404 });
  const data = await readFile(path.join(process.cwd(), 'fonts', file));
  return new Response(new Uint8Array(data), {
    headers: {
      'Content-Type': 'font/woff2',
      'Access-Control-Allow-Origin': '*',
      'Cache-Control': 'public, max-age=31536000, immutable',
      'X-Content-Type-Options': 'nosniff',
    },
  });
}
