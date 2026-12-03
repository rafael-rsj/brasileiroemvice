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
  cheia?: boolean; foco?: string;
};
export type Props = {gancho: string; periodo: string; eventos: Evento[]; musica?: string | null; bpm?: number;
  capa?: {img?: string | null; foco?: string; cheia?: boolean}; contagem?: boolean};

const EMO: Record<string, string> = {
  SHOW: '🎤', FESTA: '🎉', TEATRO: '🎭', FEIRA: '🛍', GASTRONOMIA: '🍔', ESPORTE: '⚽', 'FAMÍLIA': '👨‍👩‍👧', CULTURA: '🎨',
};

export const FPS = 30;
export const T = 12;        // transição
// tempos no compasso da música: cada corte cai na batida. Mais rápido (pedido do Rafael): capa 4 tempos, evento 5, fim 4
export const tempos = (bpm = 124) => {
  const b = (FPS * 60) / bpm;
  return {capa: Math.round(4 * b) + T, evento: Math.round(5 * b) + T, fim: Math.round(4 * b) + T};
};
export const duracao = (n: number, bpm?: number) => {
  const t = tempos(bpm);
  return t.capa + n * t.evento + t.fim - (n + 1) * T;
};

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

const Capa: React.FC<{gancho: string; periodo: string; n: number; img?: string | null; foco?: string; dur: number; contagem?: boolean; cheia?: boolean}> = ({gancho, periodo, n, img, foco, dur, contagem = true, cheia = true}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const chip = spring({frame: f - 2, fps, config: {damping: 14}});
  const caixa = spring({frame: f - 18, fps, config: {damping: 12}});
  const conta = Math.round(interpolate(f, [18, 34], [0, n], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}));
  const tam = gancho.length <= 16 ? 170 : gancho.length <= 26 ? 140 : 116;
  const s = src(img);
  return (
    <AbsoluteFill style={{background: K, fontFamily: FONT, overflow: 'hidden'}}>
      {s && !cheia ? (
        <>
          {/* cartaz/arte: inteiro, sem texto nosso por cima do texto dele */}
          <Img src={s} style={{position: 'absolute', inset: -120, width: 'calc(100% + 240px)', height: 'calc(100% + 240px)', objectFit: 'cover',
            filter: 'blur(40px) brightness(.45)', transform: `scale(${interpolate(f, [0, dur], [1.05, 1.15])})`}} />
          <Img src={s} style={{position: 'absolute', left: 0, top: 150, width: 1080, height: 1100, objectFit: 'contain', objectPosition: '50% 30%',
            WebkitMaskImage: 'linear-gradient(180deg,transparent 0,#000 7%,#000 80%,transparent 100%)',
            maskImage: 'linear-gradient(180deg,transparent 0,#000 7%,#000 80%,transparent 100%)',
            transform: `scale(${interpolate(f, [0, dur], [1.0, 1.05])})`}} />
          <div style={{position: 'absolute', left: 0, right: 0, bottom: 0, height: 900, background: 'linear-gradient(180deg,rgba(0,0,0,0),rgba(0,0,0,.85) 45%)'}} />
        </>
      ) : s ? (
        <>
          {/* já abre com foto de verdade em movimento: é o que segura o dedo no primeiro segundo */}
          <Img src={s} style={{position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', objectPosition: foco || '50% 40%',
            transform: `scale(${interpolate(f, [0, dur], [1.18, 1.04])})`, filter: 'saturate(1.12) contrast(1.05)'}} />
          <div style={{position: 'absolute', inset: 0, background: 'linear-gradient(180deg,rgba(0,0,0,.55) 0%,rgba(0,0,0,.05) 30%,rgba(0,0,0,.35) 52%,rgba(0,0,0,.92) 80%)'}} />
        </>
      ) : (
        <div style={{position: 'absolute', inset: 0, background: Y}} />
      )}
      <div style={{position: 'absolute', left: 64, top: 150}}><Selo /></div>
      <div style={{position: 'absolute', left: 64, right: 64, bottom: 400, display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 30}}>
        <div style={{transform: `translateX(${(1 - chip) * -400}px)`, opacity: chip,
          background: s ? Y : K, color: s ? K : Y, borderRadius: 14, padding: '12px 24px', fontWeight: 800, fontSize: 38, letterSpacing: 4}}>
          {periodo.toUpperCase()}
        </div>
        <div style={{fontWeight: 900, fontSize: tam, lineHeight: 0.98, letterSpacing: -5, textShadow: s ? '0 6px 30px rgba(0,0,0,.45)' : 'none'}}>
          <Palavras texto={gancho} inicio={2} passo={3} cor={s ? '#fff' : K} destaque={s ? Y : undefined} />
        </div>
        {contagem && <div style={{fontWeight: 800, fontSize: 56, transform: `translateY(${(1 - caixa) * 80}px)`, opacity: caixa}}>
          <span style={{color: s ? Y : K, fontWeight: 900}}>{conta}</span><span style={{color: s ? '#fff' : K}}> {n === 1 ? 'dica' : 'rolês'} em Cascavel 👇</span>
        </div>}
      </div>
    </AbsoluteFill>
  );
};

const CartaoEvento: React.FC<{e: Evento; i: number; n: number; dur: number}> = ({e, i, n, dur}) => {
  const D_EVENTO = dur;
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const img = src(e.img);
  const zoom = interpolate(f, [0, D_EVENTO], [1.0, 1.12]);
  const desl = interpolate(f, [0, D_EVENTO], [0, i % 2 ? -40 : 40]);
  const cartao = spring({frame: f - 3, fps, config: {damping: 14, stiffness: 170}});
  const tag = spring({frame: f - 8, fps, config: {damping: 10, stiffness: 160}});
  const dia = spring({frame: f - 11, fps, config: {damping: 11, stiffness: 160}});
  const local = interpolate(f, [24, 36], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const cat = (e.categoria || 'ROLÊ').toUpperCase();
  const quando = [e.dia, e.hora].filter(Boolean).join(' · ');
  return (
    <AbsoluteFill style={{background: K, fontFamily: FONT, overflow: 'hidden'}}>
      {img && e.cheia ? (
        // foto de verdade: tela cheia com zoom lento na direção do assunto (Ken Burns)
        <Img src={img} style={{position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover',
          objectPosition: e.foco || '50% 40%', transformOrigin: e.foco || '50% 40%', filter: 'saturate(1.1) contrast(1.04)',
          transform: `scale(${interpolate(f, [0, D_EVENTO], i % 2 ? [1.16, 1.04] : [1.04, 1.16])})`}} />
      ) : img ? (
        <>
          <Img src={img} style={{position: 'absolute', inset: -120, width: 'calc(100% + 240px)', height: 'calc(100% + 240px)',
            objectFit: 'cover', filter: 'blur(36px) brightness(.62) saturate(1.2)', transform: `scale(${zoom}) translateX(${desl}px)`}} />
          {/* cartaz integrado à tela: largura toda, sem moldura, as bordas se dissolvem no fundo (imersivo) */}
          <Img src={img} style={{position: 'absolute', left: 0, top: 150, width: 1080, height: 1180, objectFit: 'contain', objectPosition: '50% 30%',
            WebkitMaskImage: 'linear-gradient(180deg,transparent 0,#000 7%,#000 80%,transparent 100%)',
            maskImage: 'linear-gradient(180deg,transparent 0,#000 7%,#000 80%,transparent 100%)',
            transform: `scale(${interpolate(f, [0, D_EVENTO], [1.0, 1.06])})`}} />
        </>
      ) : (
        <AbsoluteFill style={{background: `radial-gradient(120% 80% at ${50 + desl}% 30%, #3a3110, ${K} 60%)`}}>
          <div style={{position: 'absolute', left: 0, right: 0, top: 420, textAlign: 'center', fontSize: 300,
            transform: `scale(${zoom}) rotate(${desl / 4}deg)`}}>{EMO[cat] || '✨'}</div>
        </AbsoluteFill>
      )}
      <div style={{position: 'absolute', left: 0, right: 0, bottom: 0, height: 1000,
        background: 'linear-gradient(180deg,rgba(17,17,17,0),rgba(17,17,17,.88) 45%,rgba(17,17,17,.97))'}} />
      <div style={{position: 'absolute', left: 0, right: 0, top: 0, height: 420, background: 'linear-gradient(180deg,rgba(0,0,0,.55),rgba(0,0,0,0))'}} />
      {/* progresso */}
      <div style={{position: 'absolute', left: 64, right: 64, top: 110, display: 'flex', gap: 10}}>
        {Array.from({length: n}).map((_, k) => (
          <div key={k} style={{flex: 1, height: 8, borderRadius: 8, background: k < i ? Y : 'rgba(255,255,255,.25)', overflow: 'hidden'}}>
            {k === i && <div style={{height: '100%', width: `${interpolate(f, [0, D_EVENTO], [0, 100])}%`, background: Y}} />}
          </div>
        ))}
      </div>
      <div style={{position: 'absolute', left: 64, top: 150}}><Selo /></div>
      <div style={{position: 'absolute', left: 64, right: 150, bottom: 360, transform: `translateY(${(1 - cartao) * 500}px)`, opacity: cartao}}>
        <span style={{display: 'inline-block', background: Y, color: K, borderRadius: 12, padding: '12px 24px', fontWeight: 800,
          fontSize: 34, letterSpacing: 3, transform: `scale(${tag})`}}>{EMO[cat] || '✨'} {cat}</span>
        {quando && (
          <div style={{marginTop: 26, fontWeight: 900, fontSize: 70, color: Y, letterSpacing: -2,
            transform: `perspective(600px) rotateX(${(1 - dia) * 90}deg)`, transformOrigin: 'top'}}>{quando}</div>
        )}
        <div style={{marginTop: 14, fontWeight: 900, fontSize: e.nome.length <= 20 ? 116 : e.nome.length <= 34 ? 94 : 78,
          lineHeight: 1.0, letterSpacing: -4, color: '#fff'}}>
          <Palavras texto={e.nome} inicio={10} passo={3} />
        </div>
        {e.onde && <div style={{marginTop: 22, fontWeight: 700, fontSize: 46, color: '#e8e8e8', opacity: local,
          transform: `translateX(${(1 - local) * -60}px)`}}>📍 {e.onde}</div>}
        {e.preco && <div style={{marginTop: 10, fontWeight: 700, fontSize: 42, color: '#cfcfcf', opacity: local}}>🎟 {e.preco}</div>}
        {e.info && <div style={{marginTop: 14, fontWeight: 600, fontSize: 38, lineHeight: 1.3, color: '#d8d8d8', opacity: local}}>{e.info}</div>}
      </div>
      {e.credito && <div style={{position: 'absolute', right: 64, top: 176, fontWeight: 500, fontSize: 17, color: 'rgba(255,255,255,.45)', maxWidth: 520, textAlign: 'right'}}>{e.credito}</div>}
      {/* flash rápido na batida do corte */}
      <AbsoluteFill style={{background: '#fff', opacity: interpolate(f, [T - 2, T + 4], [0.22, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}), pointerEvents: 'none'}} />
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
        <Palavras texto="salva e marca quem vai com você" inicio={4} passo={3} />
      </div>
      <div style={{position: 'absolute', top: 1330, left: 60, right: 60, textAlign: 'center', fontWeight: 700, fontSize: 44,
        color: Y, opacity: interpolate(f, [26, 36], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}}>
        segue o @guizocascavel 🔔
      </div>
    </AbsoluteFill>
  );
};

export const AgendaReel: React.FC<Props> = ({gancho, periodo, eventos, musica, bpm, capa, contagem}) => {
  const tp = tempos(bpm);
  const trans = [slide({direction: 'from-right'}), wipe({direction: 'from-left'}), slide({direction: 'from-bottom'}), fade()];
  const m = src(musica);
  return (
    <AbsoluteFill style={{background: K}}>
      <FontFace />
      {m && <Audio src={m} volume={(f) => interpolate(f, [duracao(eventos.length, bpm) - 40, duracao(eventos.length, bpm)], [0.9, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})} />}
      <TransitionSeries>
        <TransitionSeries.Sequence durationInFrames={tp.capa}><Capa gancho={gancho} periodo={periodo} n={eventos.length} img={capa?.img ?? eventos[0]?.img} foco={capa?.foco ?? eventos[0]?.foco} dur={tp.capa} contagem={contagem !== false} cheia={capa ? capa.cheia !== false : !!eventos[0]?.cheia} /></TransitionSeries.Sequence>
        {eventos.map((e, i) => (
          <React.Fragment key={i}>
            <TransitionSeries.Transition presentation={trans[i % trans.length] as any} timing={springTiming({config: {damping: 200}, durationInFrames: T})} />
            <TransitionSeries.Sequence durationInFrames={tp.evento}><CartaoEvento e={e} i={i} n={eventos.length} dur={tp.evento} /></TransitionSeries.Sequence>
          </React.Fragment>
        ))}
        <TransitionSeries.Transition presentation={fade()} timing={linearTiming({durationInFrames: T})} />
        <TransitionSeries.Sequence durationInFrames={tp.fim}><Fim /></TransitionSeries.Sequence>
      </TransitionSeries>
    </AbsoluteFill>
  );
};
