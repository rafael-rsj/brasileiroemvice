import React from 'react';
import {AbsoluteFill, Audio, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig, Sequence} from 'remotion';

// Reel de serviço: 1 assunto, foto real, uma informação por vez entrando na lista (dá pra pausar e printar) e "Segue o guizo".
const Y = '#FFD21F', K = '#111111', FONT = 'GuizoFont';
export type Item = {marca: string; nome: string; info?: string};
export type DicaProps = {gancho: string; destaque?: string; selo?: string; img: string; foco?: string; credito?: string; titulo: string; itens: Item[];
  rodape?: string; fim?: string; musica?: string | null};
const CAPA = 66, PASSO = 40, SEGURA = 80, FIM = 72;
export const durDica = (n: number) => CAPA + n * PASSO + SEGURA + FIM;
const cl = {extrapolateLeft: 'clamp' as const, extrapolateRight: 'clamp' as const};

const Logo: React.FC<{escuro?: boolean}> = ({escuro = true}) => (
  <Img src={staticFile(escuro ? 'selo.png' : 'selo.png')} style={{height: 92}} />
);

const Gancho: React.FC<DicaProps> = ({gancho, destaque, selo, img, foco, credito}) => {
  const f = useCurrentFrame(); const {fps} = useVideoConfig();
  const tam = gancho.length <= 22 ? 168 : gancho.length <= 36 ? 142 : 118;
  return (
    <AbsoluteFill style={{background: K, overflow: 'hidden'}}>
      <Img src={staticFile(img)} style={{position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', objectPosition: foco || '50% 40%',
        transform: `scale(${interpolate(f, [0, CAPA], [1.02, 1.14])})`}} />
      <div style={{position: 'absolute', inset: 0, background: 'linear-gradient(180deg,rgba(0,0,0,.5) 0,rgba(0,0,0,.05) 26%,rgba(0,0,0,.45) 50%,rgba(0,0,0,.94) 78%)'}} />
      <div style={{position: 'absolute', left: 64, top: 210}}><Logo /></div>
      {selo && <div style={{position: 'absolute', right: 64, top: 226, background: Y, color: K, borderRadius: 40, padding: '14px 28px', fontWeight: 900, fontSize: 34, letterSpacing: 3}}>{selo}</div>}
      <div style={{position: 'absolute', left: 64, right: 90, bottom: 470, fontWeight: 900, fontSize: tam, lineHeight: 1.0, letterSpacing: -5, color: '#fff', textShadow: '0 6px 30px rgba(0,0,0,.5)'}}>
        {gancho.split(' ').map((w, i) => {
          const s = spring({frame: f + 6 - i * 2, fps, config: {damping: 14, stiffness: 200}});
          const forte = (destaque || '').split(' ').includes(w);
          return <span key={i} style={{display: 'inline-block', marginRight: '.22em', color: forte ? Y : '#fff', transform: `translateY(${(1 - s) * 40}px)`, opacity: 0.35 + 0.65 * s}}>{w}</span>;
        })}
      </div>
      {credito && <div style={{position: 'absolute', right: 40, bottom: 330, fontSize: 18, color: 'rgba(255,255,255,.5)'}}>{credito}</div>}
    </AbsoluteFill>
  );
};

const Lista: React.FC<DicaProps> = ({titulo, itens, img, foco, rodape}) => {
  const f = useCurrentFrame(); const {fps} = useVideoConfig();
  const total = itens.length * PASSO + SEGURA;
  const grande = itens.length <= 4;
  return (
    <AbsoluteFill style={{background: K, overflow: 'hidden'}}>
      <Img src={staticFile(img)} style={{position: 'absolute', inset: -60, width: 1200, height: 2040, objectFit: 'cover', objectPosition: foco || '50% 40%', filter: 'blur(24px) brightness(.45)',
        transform: `scale(${interpolate(f, [0, total], [1.05, 1.18])})`}} />
      <div style={{position: 'absolute', left: 64, right: 64, top: 210}}>
        <Logo />
        <div style={{fontWeight: 900, fontSize: 84, letterSpacing: -3, lineHeight: 1.02, color: Y, marginTop: 34}}>{titulo}</div>
        <div style={{marginTop: 26}}>
          {itens.map((it, i) => {
            const s = spring({frame: f - 4 - i * PASSO, fps, config: {damping: 15, stiffness: 170}});
            const novo = interpolate(f, [4 + i * PASSO, 10 + i * PASSO, 34 + i * PASSO, 46 + i * PASSO], [0, 1, 1, 0], cl);
            return (
              <div key={i} style={{display: 'flex', alignItems: 'center', gap: 30, padding: grande ? '42px 32px' : '20px 28px', marginTop: grande ? 22 : 16, borderRadius: 26, opacity: s,
                transform: `translateX(${(1 - s) * 260}px)`, background: `rgba(${Math.round(28 + 227 * novo)},${Math.round(28 + 182 * novo)},${Math.round(28 + 3 * novo)},.96)`}}>
                <div style={{width: 300, flex: 'none', fontWeight: 900, fontSize: it.marca.length <= 6 ? 74 : it.marca.length <= 9 ? 56 : 46, letterSpacing: -2, lineHeight: 1, color: novo > 0.5 ? K : Y}}>{it.marca}</div>
                <div style={{color: novo > 0.5 ? K : '#fff'}}>
                  <div style={{fontWeight: 800, fontSize: grande ? 56 : 43, lineHeight: 1.12, letterSpacing: -1}}>{it.nome}</div>
                  {it.info && <div style={{fontWeight: 600, fontSize: grande ? 40 : 32, lineHeight: 1.22, marginTop: 6, opacity: .85}}>{it.info}</div>}
                </div>
              </div>
            );
          })}
        </div>
        {rodape && <div style={{fontWeight: 600, fontSize: 28, lineHeight: 1.3, color: 'rgba(255,255,255,.7)', marginTop: 26, opacity: interpolate(f, [itens.length * PASSO, itens.length * PASSO + 12], [0, 1], cl)}}>{rodape}</div>}
      </div>
      <div style={{position: 'absolute', left: 0, bottom: 0, height: 12, width: `${interpolate(f, [0, total], [0, 100])}%`, background: Y}} />
    </AbsoluteFill>
  );
};

const Fim: React.FC<{frase?: string}> = ({frase}) => {
  const f = useCurrentFrame(); const {fps} = useVideoConfig();
  const p = spring({frame: f, fps, config: {damping: 9, stiffness: 150}});
  return (
    <AbsoluteFill style={{background: Y, alignItems: 'center', textAlign: 'center', color: K}}>
      <div style={{position: 'absolute', top: 360, transform: `scale(${p}) rotate(${Math.sin(f / 4) * 5}deg)`}}><div style={{width: 340, height: 340, borderRadius: 170, background: K, display: 'flex', alignItems: 'center', justifyContent: 'center'}}><Img src={staticFile('simbolo.png')} style={{height: 230}} /></div></div>
      <div style={{position: 'absolute', top: 760, left: 40, right: 40, fontWeight: 900, fontSize: 210, letterSpacing: -9, lineHeight: .9, transform: `scale(${0.8 + 0.2 * p})`}}>Segue o guizo</div>
      <div style={{position: 'absolute', top: 1210, left: 90, right: 90, fontWeight: 700, fontSize: 50, lineHeight: 1.25}}>{frase || 'O que mexe com Cascavel, todo dia no teu feed'}</div>
      <div style={{position: 'absolute', top: 1420, background: K, color: Y, borderRadius: 60, padding: '26px 54px', fontWeight: 900, fontSize: 54}}>@guizocascavel</div>
    </AbsoluteFill>
  );
};

export const DicaReel: React.FC<DicaProps> = (p) => {
  const n = p.itens.length, dl = n * PASSO + SEGURA, d = durDica(n);
  return (
    <AbsoluteFill style={{background: K, fontFamily: FONT}}>
      <style>{`@font-face{font-family:${FONT};src:url('${staticFile('Montserrat.ttf')}');font-weight:100 900}`}</style>
      {p.musica && <Audio src={staticFile(p.musica)} volume={(f) => interpolate(f, [d - 30, d], [0.85, 0], cl)} />}
      <Sequence durationInFrames={CAPA}><Gancho {...p} /></Sequence>
      <Sequence from={CAPA} durationInFrames={dl}><Lista {...p} /></Sequence>
      <Sequence from={CAPA + dl} durationInFrames={FIM}><Fim frase={p.fim} /></Sequence>
    </AbsoluteFill>
  );
};
