import React from 'react';
import {Composition} from 'remotion';
import {AgendaReel, duracao, FPS, Props} from './AgendaReel';
import {DicaReel, durDica} from './DicaReel';

const exemplo: Props = {gancho: 'O fds tá recheado', periodo: '04 a 06/12', eventos: [{nome: 'Teste', dia: 'SEX 04', hora: '20h'}], musica: null};

export const Root: React.FC = () => (
  <>
  <Composition id="DicaReel" component={DicaReel as any} fps={FPS} width={1080} height={1920} durationInFrames={300}
    defaultProps={{gancho: 'Teste', img: 'capa.jpg', titulo: 'Teste', itens: []} as any}
    calculateMetadata={({props}: any) => ({durationInFrames: durDica(props.itens.length)})} />
  <Composition id="AgendaReel" component={AgendaReel as any} fps={FPS} width={1080} height={1920}
    durationInFrames={duracao(exemplo.eventos.length)} defaultProps={exemplo}
    calculateMetadata={({props}: any) => ({durationInFrames: duracao(props.eventos.length, props.bpm)})} />
  </>
);
