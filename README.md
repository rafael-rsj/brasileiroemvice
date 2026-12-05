# guizo — o que acontece em Cascavel (PR)

Robô do perfil **@guizocascavel**. Roda sozinho no GitHub Actions (`.github/workflows/guizo.yml`), publica pela
API oficial do Instagram e conversa com o Rafael pelo Telegram (@guizoo_bot).

## O ciclo

```
fontes (sites, agenda, pautas do dono)
   └─> IA escolhe a pauta e escreve ──> arte (HTML -> imagem) ──> PORTÃO DE QUALIDADE ──> publica
                 ▲                                                                           │
                 └──────── aprende: métricas dos posts (1x por dia) <────────────────────────┘
```

- **Manual vivo** (`config/aprendizados.md`): tudo que o Rafael aprovou ou corrigiu. A IA lê antes de escolher
  pauta, escrever, escolher foto e revisar a arte. Para ensinar algo novo, acrescente uma linha lá.
- **Portão de qualidade**: a arte é comparada com as referências aprovadas (`referencias_arte`) e recebe nota.
  Abaixo de `nota_minima_arte`, o robô refaz nesta ordem: imagem IA no padrão herói (só rolê, evento, novidade e
  post de conversa) → foto de banco ilustrativa (notícia de verdade nunca leva IA) → capa de texto (último recurso).
  Tudo fica registrado em `state/qualidade.json`; se sair algo abaixo da nota, chega aviso no Telegram.
- **Métricas** (`src/metricas.py`, `state/metricas.json`): todo dia às 07:10 o robô lê curtidas, comentários e,
  se a Meta liberar, alcance, salvos e envios. O resumo entra no pedido de pauta ("o que o público do guizo
  responde") e toda segunda vai um relatório no Telegram.

- **Avisos e custo**: se uma rodada quebra (crédito da IA acabou, token vencido, erro), chega aviso no Telegram,
  1 por dia por tipo de erro. O gasto de IA por tarefa fica em `state/uso_ia.json` e entra no relatório de segunda.
  A triagem (plantão, pauta do dono, leitura de cartaz) usa o modelo leve; escrever e revisar arte usa o principal.

## Grade (horário de Brasília)

| Hora | O que roda | Comando |
|---|---|---|
| 07:10 | métricas do dia; segunda: stories "A semana"; story do clima só se fugir do normal | `clima` |
| 08:10 | 1º post do dia | `post` |
| 08:31 | agendados da manhã (`config/pronto.json` com `publicar_em`) | `plantao` |
| 09:40 sáb/dom | stories "Hoje em Cascavel" | `hoje` |
| 11:40 | evento em destaque | `destaque` |
| 17:20 | post (ter: gasolina · qua: lista · qui: agenda do fim de semana) | `post` / `agenda` |
| 19:30 seg, qui, sáb | reel montado e mandado no Telegram, sem música, com capa e legenda | `reel` |
| 21:10 dom a qui | stories "Amanhã em Cascavel" | `story` |
| de hora em hora | plantão (urgente), comentários, pautas do Telegram/direct | `plantao`, `comments` |

Regras fixas: nada é publicado entre 0h e 7h; no máximo 3 posts no feed por dia; story nunca repete o feed.

## Arquivos que você mexe

- `config/settings.yaml`: fontes, limites e botões (`ativo`, `reel_manual`, `reel_dias`, `radar_ativo`, `nota_minima_arte`).
- `config/aprendizados.md`: o manual vivo.
- `config/pautas.yaml`: pautas suas, entram na frente da fila (também chegam pelo Telegram).
- `config/pronto.json`: post pronto ou agendado. Campos: `slides` (artes prontas) ou `titulo`/`legenda`/`img`,
  `colab`, `marcar`, `ia`, `publicar_em` ("AAAA-MM-DDTHH:MM"). O robô apaga o arquivo depois de publicar.
- `config/eventos_radar.yaml`, `config/listas.yaml`: eventos e listas levantados à mão.
- `config/imagens.yaml`: imagens IA sob medida (`imagens` gera em `media/ia/<nome>.jpg`).

## Código

| Arquivo | Papel |
|---|---|
| `src/main.py` | todos os comandos e a ordem das coisas |
| `src/writer.py` | a IA: pauta, texto, agenda, revisão de arte, escolha de foto |
| `src/art.py` | as artes (HTML renderizado em imagem) |
| `src/news.py`, `src/events.py` | coleta de notícias e de agenda |
| `src/foto_ia.py` | imagem ilustrativa (padrão herói) |
| `src/reel.py`, `remotion/` | reels |
| `src/instagram.py`, `src/facebook.py` | publicação pela API oficial |
| `src/radar.py` | Telegram: pautas, envio do reel, avisos |
| `src/metricas.py` | resultado dos posts e aprendizado |

## Testar sem publicar

Actions → guizo → Run workflow → comando e `dry_run = 1`. A prévia sai em `media/preview`.
Comandos: `post`, `destaque`, `agenda`, `lista`, `combustivel`, `reel`, `story`, `hoje`, `semana`, `clima`,
`plantao`, `pronto`, `comments`, `metricas`, `imagens`, `fontes`, `teste_telegram`.

## Limites que o robô respeita

Só usa a API oficial. Não segue nem deixa de seguir ninguém, não manda direct em massa e não lê outros perfis
quando a Meta recusa (o radar se desliga sozinho por 7 dias no primeiro erro de permissão).
