# Fila de posts prontos

Cada arquivo `.json` aqui é um post agendado, no mesmo formato do `config/pronto.json`, com a hora obrigatória:

    "publicar_em": "2026-12-28T11:30"

Horário de Brasília. Sem esse campo o arquivo é tratado como rascunho e não sai. O robô publica um por rodada,
do mais antigo para o mais novo, e apaga o arquivo depois de publicar.
