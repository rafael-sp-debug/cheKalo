#!/usr/bin/env bash
# Revisión automática antes de enviar la entrega. Solo lee; no cambia nada.
# Uso, desde la raíz del repositorio:
#   despliegue/revisar-entrega.sh               # textos, llaves y pruebas
#   despliegue/revisar-entrega.sh <dominio>     # además, el servidor desplegado
# Sale con código 1 si algo falla. Lo que no se puede revisar solo está en docs/lista-de-entrega.md.
set -uo pipefail

dominio="${1:-}"

fallos=0
bien() { printf '  ok     %s\n' "$1"; }
mal() { printf '  FALLA  %s\n' "$1"; fallos=$((fallos + 1)); }

palabras() { sed '/<!--/,/-->/d' "$1" | wc -w; }

echo "Textos"
for par in "docs/descripcion.md 500" "docs/instrucciones-de-prueba.md 1000"; do
  read -r archivo maximo <<<"$par"
  if [ ! -f "$archivo" ]; then mal "$archivo no existe"; continue; fi
  n=$(palabras "$archivo")
  if [ "$n" -le "$maximo" ]; then bien "$archivo: $n de $maximo palabras"; else mal "$archivo: $n palabras, máximo $maximo"; fi
  if grep -q '<!--' "$archivo"; then mal "$archivo todavía tiene el comentario de borrador"; fi
  marcas=$(sed '/<!--/,/-->/d' "$archivo" | grep -oE '\[comprobar[^]]*\]|<página>|<bot>' | sort -u | tr '\n' ' ')
  if [ -n "$marcas" ]; then mal "$archivo tiene marcas sin llenar: $marcas"; fi
done
if grep -qi 'borrador' README.md; then mal "README.md dice «borrador»"; else bien "README.md no dice «borrador»"; fi

echo "Llaves en el historial"
# El token de tests/compartido/test_config.py es falso a propósito; se excluye por su texto.
coincidencias=$(git log -p --all | grep -nE 'whsec_[A-Za-z0-9+/=]{20,}|[0-9]{8,10}:[A-Za-z0-9_-]{35}' | grep -vc 'AAsecreto_del_bot_')
if [ "$coincidencias" -eq 0 ]; then bien "sin llaves ni tokens"; else mal "$coincidencias líneas parecen llaves o tokens"; fi
if git log --all --name-only --format= | grep -qE '(^|/)\.env$'; then mal ".env aparece en el historial"; else bien "sin .env en el historial"; fi

echo "Pruebas"
if command -v pytest >/dev/null && resultado=$(pytest -q 2>&1 | tail -1) && [[ "$resultado" == *passed* && "$resultado" != *failed* ]]; then
  bien "pytest: $resultado"
else
  mal "pytest: ${resultado:-no se encontró pytest; activa el entorno virtual}"
fi

if [ -n "$dominio" ]; then
  echo "Servidor ($dominio)"
  codigo() { curl -s -m 10 -o /dev/null -w '%{http_code}' "$@"; }
  [ "$(codigo "https://$dominio/salud")" = 200 ] && bien "/salud 200 con certificado válido" || mal "/salud no responde 200 por HTTPS"
  [ "$(codigo -X POST "https://$dominio/webhooks/pey" -d '{}')" = 400 ] && bien "webhook vacío 400" || mal "el webhook vacío no responde 400 (503: falta el secreto)"
  [ "$(codigo "https://$dominio/")" = 200 ] && bien "página 200" || mal "la página no responde 200"
  config=$(curl -s -m 10 "https://$dominio/api/publico/config")
  if [[ "$config" == *'"bot_usuario":"'* ]]; then bien "la página enlaza al bot"; else mal "la página no tiene bot (falta TELEGRAM_BOT_USUARIO): $config"; fi
  [ "$(codigo -m 5 "http://$dominio:8000/salud")" = 000 ] && bien "puerto 8000 cerrado hacia fuera" || mal "el puerto 8000 responde desde fuera"
fi

echo
if [ "$fallos" -eq 0 ]; then echo "Todo bien. Sigue con docs/lista-de-entrega.md."; else echo "$fallos fallas."; exit 1; fi
