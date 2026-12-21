#!/bin/bash
set -euo pipefail

if [ ! -f /kit/datos/sql/01_esquema.sql ]; then
  echo "No se encontró el kit en /kit. Descomprima Kit_Equipos en data/ o defina KIT_DIR en .env" >&2
  exit 1
fi

cd /kit/datos
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -f sql/01_esquema.sql -f sql/02_carga.sql -f sql/03_capa_semantica.sql

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v ro_password="$CENTINELA_RO_PASSWORD" <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
CREATE ROLE centinela_ro LOGIN PASSWORD :'ro_password';
ALTER ROLE centinela_ro SET search_path TO centinela;
GRANT USAGE ON SCHEMA centinela TO centinela_ro;
ALTER FUNCTION centinela.fecha_corte() SECURITY DEFINER SET search_path = centinela;
DO $$
DECLARE v record;
BEGIN
  FOR v IN SELECT table_name FROM information_schema.views
           WHERE table_schema = 'centinela' AND table_name LIKE 'v\_%' LOOP
    EXECUTE format('GRANT SELECT ON centinela.%I TO centinela_ro', v.table_name);
  END LOOP;
END $$;
SQL
