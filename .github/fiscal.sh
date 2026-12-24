#!/usr/bin/env bash
# Chama no guizo.yml a próxima tarefa atrasada da grade. Se já tem rodada em andamento ou esperando, não faz nada:
# o GitHub guarda só UMA rodada na espera, e chamar outra cancelaria a que está lá.
set -u
git pull -q --rebase origin main || true
python3 src/fiscal.py --resumo || exit 0
read -r CMD SLOT <<< "$(python3 src/fiscal.py)"
if [ -z "${CMD:-}" ]; then echo "Fiscal: nada atrasado."; exit 0; fi
OCUPADAS=$(gh run list --repo "$GITHUB_REPOSITORY" --workflow guizo.yml --limit 20 --json databaseId,status \
  --jq "[.[] | select(.status != \"completed\" and .databaseId != ${MINHA_RODADA:-0})] | length") || exit 0
if [ "$OCUPADAS" != "0" ]; then echo "Fiscal: $SLOT está atrasado, mas já tem rodada na fila. Fica pra próxima passada."; exit 0; fi
echo "Fiscal: chamando $CMD ($SLOT)."
gh workflow run guizo.yml --repo "$GITHUB_REPOSITORY" --ref main -f comando="$CMD" -f dry_run=0 -f origem=fiscal -f slot="$SLOT" || true
exit 0
