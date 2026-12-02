import React from 'react';
import {Composition} from 'remotion';
import {AgendaReel, duracao, FPS, Props} from './AgendaReel';

const exemplo: Props = {gancho: 'O fds tá recheado', periodo: '04 a 06/12', eventos: [{nome: 'Teste', dia: 'SEX 04', hora: '20h'}], musica: null};

export const Root: React.FC = () => (
  <Composition id="AgendaReel" component={AgendaReel as any} fps={FPS} width={1080} height={1920}
    durationInFrames={duracao(exemplo.eventos.length)} defaultProps={exemplo}
    calculateMetadata={({props}: any) => ({durationInFrames: duracao(props.eventos.length, props.bpm)})} />
);
