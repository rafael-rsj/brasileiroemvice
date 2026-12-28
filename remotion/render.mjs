// uso: node render.mjs props.json saida.mp4
import {bundle} from '@remotion/bundler';
import {renderMedia, selectComposition} from '@remotion/renderer';
import fs from 'fs';
import path from 'path';
const [,, propsFile, out] = process.argv;
const inputProps = JSON.parse(fs.readFileSync(propsFile, 'utf8'));
const browserExecutable = process.env.REMOTION_CHROME || undefined;
const serveUrl = await bundle({entryPoint: path.resolve('src/index.ts'), publicDir: path.resolve('public')});
const composition = await selectComposition({serveUrl, id: inputProps.itens ? 'DicaReel' : 'AgendaReel', inputProps, browserExecutable});
await renderMedia({composition, serveUrl, codec: 'h264', outputLocation: out, inputProps, browserExecutable,
  concurrency: 2, crf: Number(process.env.REEL_CRF || 20), chromiumOptions: {gl: 'swangle'},
  onProgress: ({progress}) => { if (Math.round(progress * 100) % 25 === 0) process.stdout.write(`${Math.round(progress * 100)}% `); }});
console.log('\nok', out);
