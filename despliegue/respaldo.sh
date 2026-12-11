#!/usr/bin/env bash
# Copia diaria consistente de la base (sqlite3 .backup respeta el WAL). Se conservan 14 días.
set -euo pipefail

BASE="${RUTA_BD:-/opt/chekalo/data/chekalo.db}"
DESTINO="${DESTINO_RESPALDOS:-/opt/chekalo/respaldos}"

mkdir -p "$DESTINO"
chmod 700 "$DESTINO"
archivo="$DESTINO/chekalo-$(date +%F).db"
sqlite3 "$BASE" ".backup '$archivo'"
chmod 600 "$archivo"
find "$DESTINO" -name 'chekalo-*.db' -mtime +14 -delete
