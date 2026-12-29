#!/usr/bin/env bash
# Chama no guizo.yml a próxima tarefa atrasada da grade. Se já tem rodada em andamento ou esperando, não faz nada:
# o GitHub guarda só UMA rodada na espera, e chamar outra cancelaria a que está lá.
# No fim, garante que o fiscal continue acordado: o relógio do GitHub só dispara umas 8 das 68 vezes marcadas (28/12).
set -u
R="$GITHUB_REPOSITORY"

chama() {
  git pull -q --rebase origin main || true
  python3 src/fiscal.py --resumo || return 0
  read -r CMD SLOT <<< "$(python3 src/fiscal.py)"
  if [ -z "${CMD:-}" ]; then echo "Fiscal: nada atrasado."; return 0; fi
  OCUPADAS=$(gh run list --repo "$R" --workflow guizo.yml --limit 20 --json databaseId,status \
    --jq "[.[] | select(.status != \"completed\" and .databaseId != ${MINHA_RODADA:-0})] | length") || return 0
  if [ "$OCUPADAS" != "0" ]; then echo "Fiscal: $SLOT está atrasado, mas já tem rodada na fila. Fica pra próxima passada."; return 0; fi
  if [ "$CMD" = plantao ]; then
    # só o fiscal chama o plantão (no máximo 1 a cada 4 min). Chamado também no fim de cada rodada, um erro virou roda sem fim (29/12)
    if [ "${GITHUB_WORKFLOW:-}" != "Fiscal da grade" ]; then echo "Fiscal: o plantão fica para o vigia."; return 0; fi
    RUINS=$(gh run list --repo "$R" --workflow guizo.yml --status completed --limit 3 --json conclusion --jq '[.[] | select(.conclusion == "failure")] | length') || return 0
    if [ "$RUINS" = "3" ]; then echo "Fiscal: as 3 últimas rodadas falharam. Não insisto no plantão."; return 0; fi
  fi
  echo "Fiscal: chamando $CMD ($SLOT)."
  gh workflow run guizo.yml --repo "$R" --ref main -f comando="$CMD" -f dry_run=0 -f origem=fiscal -f slot="$SLOT" || true
}

continua() {
  H=$(TZ=America/Sao_Paulo date +%-H)
  grep -q '^ativo: *true' config/settings.yaml || { echo "Fiscal: robô pausado, vou dormir."; return 0; }
  if [ "${GITHUB_WORKFLOW:-}" = "Fiscal da grade" ]; then
    # de madrugada só cochila 55 min por vez: em 29/12 ele dormiu às 23h, o relógio do GitHub não chamou e a manhã atrasou
    if [ "$H" -lt 6 ] || [ "$H" -ge 23 ]; then echo "Fiscal: madrugada, volto em 55 min."; sleep 3300; else
    sleep 240   # dá tempo de a tarefa chamada começar e nunca vira volta rápida
    fi
  else
    VIVOS=$(gh run list --repo "$R" --workflow fiscal.yml --limit 10 --json status --jq '[.[] | select(.status != "completed")] | length') || return 0
    if [ "$VIVOS" != "0" ]; then return 0; fi
  fi
  echo "Fiscal: marcando a próxima passada."
  gh workflow run fiscal.yml --repo "$R" --ref main || true
}

chama
continua
exit 0
