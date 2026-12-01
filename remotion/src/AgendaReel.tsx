import React from 'react';
import {
  AbsoluteFill, Audio, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig, Sequence,
} from 'remotion';
import {TransitionSeries, linearTiming, springTiming} from '@remotion/transitions';
import {slide} from '@remotion/transitions/slide';
import {wipe} from '@remotion/transitions/wipe';
import {fade} from '@remotion/transitions/fade';

const Y = '#FFD21F';
const K = '#111111';
const FONT = 'GuizoFont';

export type Evento = {
  nome: string; info?: string; credito?: string; dia?: string; hora?: string; onde?: string; preco?: string; categoria?: string; img?: string | null;
};
export type Props = {gancho: string; periodo: string; eventos: Evento[]; musica?: string | null};

const EMO: Record<string, string> = {
  SHOW: '🎤', FESTA: '🎉', TEATRO: '🎭', FEIRA: '🛍', GASTRONOMIA: '🍔', ESPORTE: '⚽', 'FAMÍLIA': '👨‍👩‍👧', CULTURA: '🎨',
};

export const FPS = 30;
export const D_CAPA = 105;  // 3,5 s
export const D_EVENTO = 135; // 4,5 s
export const D_FIM = 96;    // 3,2 s
export const T = 15;        // transição

export const duracao = (n: number) => D_CAPA + n * D_EVENTO + D_FIM - (n + 1) * T;

const src = (s?: string | null) => (!s ? null : /^(https?:|data:|file:)/.test(s) ? s : staticFile(s));

const FontFace: React.FC = () => (
  <style>{`@font-face{font-family:${FONT};src:url('${staticFile('Montserrat.ttf')}');font-weight:100 900}`}</style>
);

const Selo: React.FC<{dark?: boolean}> = ({dark = true}) => (
  <div style={{display: 'inline-flex', alignItems: 'center', gap: 12, background: dark ? K : Y, color: dark ? '#fff' : K,
    borderRadius: 60, padding: '14px 30px', fontWeight: 900, fontSize: 44, letterSpacing: -2}}>
    <span style={{color: dark ? Y : K}}>●</span> guizo
  </div>
);

// palavras entrando uma a uma (pulinho com spring)
const Palavras: React.FC<{texto: string; inicio?: number; passo?: number; cor?: string; destaque?: string}> =
  ({texto, inicio = 0, passo = 4, cor = '#fff', destaque}) => {
    const f = useCurrentFrame();
    const {fps} = useVideoConfig();
    return (
      <>
        {texto.split(' ').map((w, i) => {
          const s = spring({frame: f - inicio - i * passo, fps, config: {damping: 12, stiffness: 180}});
          return (
            <span key={i} style={{display: 'inline-block', marginRight: '0.22em', opacity: s,
              transform: `translateY(${(1 - s) * 60}px) scale(${0.7 + 0.3 * s})`,
              color: destaque && i === 0 ? destaque : cor}}>{w}</span>
          );
        })}
      </>
    );
  };

const Capa: React.FC<{gancho: string; periodo: string; n: number}> = ({gancho, periodo, n}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const chip = spring({frame: f - 4, fps, config: {damping: 14}});
  const caixa = spring({frame: f - 40, fps, config: {damping: 12}});
  const conta = Math.round(interpolate(f, [40, 70], [0, n], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}));
  const rot = interpolate(f, [0, D_CAPA], [-4, 2]);
  const tam = gancho.length <= 16 ? 170 : gancho.length <= 26 ? 140 : 116;
  return (
    <AbsoluteFill style={{background: Y, fontFamily: FONT, overflow: 'hidden'}}>
      {/* aros do guizo girando devagar no fundo */}
      {[0, 1, 2].map((i) => (
        <div key={i} style={{position: 'absolute', right: -260 + i * 40, bottom: -260 + i * 60, width: 900 - i * 200, height: 900 - i * 200,
          borderRadius: '50%', border: `22px solid rgba(17,17,17,${0.08 + i * 0.03})`, transform: `rotate(${rot * (i + 1) * 4}deg)`}} />
      ))}
      <div style={{position: 'absolute', left: 64, top: 150}}><Selo /></div>
      <div style={{position: 'absolute', left: 64, top: 470, transform: `translateX(${(1 - chip) * -400}px)`, opacity: chip,
        background: K, color: Y, borderRadius: 14, padding: '12px 24px', fontWeight: 800, fontSize: 38, letterSpacing: 4}}>
        {periodo.toUpperCase()}
      </div>
      <div style={{position: 'absolute', left: 64, right: 64, top: 570, fontWeight: 900, fontSize: tam, lineHeight: 0.98,
        letterSpacing: -5, color: K, transform: `rotate(${rot * 0.3}deg)`}}>
        <Palavras texto={gancho} inicio={4} passo={6} cor={K} />
      </div>
      <div style={{position: 'absolute', left: 64, right: 64, bottom: 380, background: K, color: '#fff', borderRadius: 28,
        padding: '34px 42px', fontWeight: 800, fontSize: 58, transform: `translateY(${(1 - caixa) * 300}px)`, opacity: caixa}}>
        <span style={{color: Y, fontWeight: 900}}>{conta}</span> rolês em Cascavel 👇
      </div>
    </AbsoluteFill>
  );
};

const CartaoEvento: React.FC<{e: Evento; i: number; n: number}> = ({e, i, n}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const img = src(e.img);
  const zoom = interpolate(f, [0, D_EVENTO], [1.0, 1.12]);
  const desl = interpolate(f, [0, D_EVENTO], [0, i % 2 ? -40 : 40]);
  const cartao = spring({frame: f - 6, fps, config: {damping: 14, stiffness: 120}});
  const tag = spring({frame: f - 14, fps, config: {damping: 10}});
  const dia = spring({frame: f - 20, fps, config: {damping: 11}});
  const local = interpolate(f, [45, 62], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const cat = (e.categoria || 'ROLÊ').toUpperCase();
  const quando = [e.dia, e.hora].filter(Boolean).join(' · ');
  return (
    <AbsoluteFill style={{background: K, fontFamily: FONT, overflow: 'hidden'}}>
      {img ? (
        <>
          <Img src={img} style={{position: 'absolute', inset: -120, width: 'calc(100% + 240px)', height: 'calc(100% + 240px)',
            objectFit: 'cover', filter: 'blur(42px) brightness(.5)', transform: `scale(${zoom}) translateX(${desl}px)`}} />
          <Img src={img} style={{position: 'absolute', left: '50%', top: 300, maxWidth: 940, maxHeight: 820, borderRadius: 28,
            boxShadow: '0 40px 90px rgba(0,0,0,.6)', transform: `translateX(-50%) scale(${interpolate(f, [0, D_EVENTO], [0.96, 1.03])}) rotate(${interpolate(f, [0, D_EVENTO], [-1.5, 1])}deg)`}} />
        </>
      ) : (
        <AbsoluteFill style={{background: `radial-gradient(120% 80% at ${50 + desl}% 30%, #3a3110, ${K} 60%)`}}>
          <div style={{position: 'absolute', left: 0, right: 0, top: 420, textAlign: 'center', fontSize: 300,
            transform: `scale(${zoom}) rotate(${desl / 4}deg)`}}>{EMO[cat] || '✨'}</div>
        </AbsoluteFill>
      )}
      <div style={{position: 'absolute', left: 0, right: 0, bottom: 0, height: 1000,
        background: 'linear-gradient(180deg,rgba(17,17,17,0),rgba(17,17,17,.94) 38%,#111)'}} />
      {/* progresso */}
      <div style={{position: 'absolute', left: 64, right: 64, top: 110, display: 'flex', gap: 10}}>
        {Array.from({length: n}).map((_, k) => (
          <div key={k} style={{flex: 1, height: 8, borderRadius: 8, background: k < i ? Y : 'rgba(255,255,255,.25)', overflow: 'hidden'}}>
            {k === i && <div style={{height: '100%', width: `${interpolate(f, [0, D_EVENTO], [0, 100])}%`, background: Y}} />}
          </div>
        ))}
      </div>
      <div style={{position: 'absolute', left: 64, top: 150}}><Selo /></div>
      <div style={{position: 'absolute', left: 64, right: 64, bottom: 300, transform: `translateY(${(1 - cartao) * 500}px)`, opacity: cartao}}>
        <span style={{display: 'inline-block', background: Y, color: K, borderRadius: 12, padding: '12px 24px', fontWeight: 800,
          fontSize: 34, letterSpacing: 3, transform: `scale(${tag})`}}>{EMO[cat] || '✨'} {cat}</span>
        {quando && (
          <div style={{marginTop: 26, fontWeight: 900, fontSize: 70, color: Y, letterSpacing: -2,
            transform: `perspective(600px) rotateX(${(1 - dia) * 90}deg)`, transformOrigin: 'top'}}>{quando}</div>
        )}
        <div style={{marginTop: 14, fontWeight: 900, fontSize: e.nome.length <= 20 ? 116 : e.nome.length <= 34 ? 94 : 78,
          lineHeight: 1.0, letterSpacing: -4, color: '#fff'}}>
          <Palavras texto={e.nome} inicio={18} passo={5} />
        </div>
        {e.onde && <div style={{marginTop: 22, fontWeight: 700, fontSize: 46, color: '#e8e8e8', opacity: local,
          transform: `translateX(${(1 - local) * -60}px)`}}>📍 {e.onde}</div>}
        {e.preco && <div style={{marginTop: 10, fontWeight: 700, fontSize: 42, color: '#cfcfcf', opacity: local}}>🎟 {e.preco}</div>}
        {e.info && <div style={{marginTop: 14, fontWeight: 600, fontSize: 38, lineHeight: 1.3, color: '#d8d8d8', opacity: local}}>{e.info}</div>}
      </div>
      <div style={{position: 'absolute', left: 64, bottom: 120, fontWeight: 700, fontSize: 32, color: 'rgba(255,255,255,.8)'}}>@guizocascavel</div>
      {e.credito && <div style={{position: 'absolute', right: 40, bottom: 124, fontWeight: 500, fontSize: 20, color: 'rgba(255,255,255,.5)'}}>{e.credito}</div>}
    </AbsoluteFill>
  );
};

const Fim: React.FC = () => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const pulo = spring({frame: f, fps, config: {damping: 7, stiffness: 140}});
  const balanco = Math.sin(f / 6) * 4;
  return (
    <AbsoluteFill style={{background: K, fontFamily: FONT, alignItems: 'center'}}>
      <Img src={staticFile('mascote_festa.png')} style={{position: 'absolute', top: 300, width: 560,
        transform: `scale(${pulo}) rotate(${balanco}deg)`}} />
      <div style={{position: 'absolute', top: 960, left: 60, right: 60, textAlign: 'center', fontWeight: 900, fontSize: 108,
        lineHeight: 1.0, letterSpacing: -4, color: '#fff'}}>
        <Palavras texto="salva e marca quem vai com você" inicio={8} passo={6} />
      </div>
      <div style={{position: 'absolute', top: 1330, left: 60, right: 60, textAlign: 'center', fontWeight: 700, fontSize: 44,
        color: Y, opacity: interpolate(f, [50, 65], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}}>
        segue o @guizocascavel 🔔
      </div>
    </AbsoluteFill>
  );
};

export const AgendaReel: React.FC<Props> = ({gancho, periodo, eventos, musica}) => {
  const trans = [slide({direction: 'from-right'}), wipe({direction: 'from-left'}), slide({direction: 'from-bottom'}), fade()];
  const m = src(musica);
  return (
    <AbsoluteFill style={{background: K}}>
      <FontFace />
      {m && <Audio src={m} volume={(f) => interpolate(f, [duracao(eventos.length) - 40, duracao(eventos.length)], [0.9, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})} />}
      <TransitionSeries>
        <TransitionSeries.Sequence durationInFrames={D_CAPA}><Capa gancho={gancho} periodo={periodo} n={eventos.length} /></TransitionSeries.Sequence>
        {eventos.map((e, i) => (
          <React.Fragment key={i}>
            <TransitionSeries.Transition presentation={trans[i % trans.length] as any} timing={springTiming({config: {damping: 200}, durationInFrames: T})} />
            <TransitionSeries.Sequence durationInFrames={D_EVENTO}><CartaoEvento e={e} i={i} n={eventos.length} /></TransitionSeries.Sequence>
          </React.Fragment>
        ))}
        <TransitionSeries.Transition presentation={fade()} timing={linearTiming({durationInFrames: T})} />
        <TransitionSeries.Sequence durationInFrames={D_FIM}><Fim /></TransitionSeries.Sequence>
      </TransitionSeries>
    </AbsoluteFill>
  );
};
