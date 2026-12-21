CREATE SCHEMA IF NOT EXISTS centinela_app;
CREATE TABLE IF NOT EXISTS centinela_app.estado (
    id integer PRIMARY KEY CHECK (id=1), contenido jsonb NOT NULL,
    actualizado_en timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS centinela_app.auditoria (
    secuencia bigint PRIMARY KEY, evento jsonb NOT NULL, huella text NOT NULL
);
CREATE TABLE IF NOT EXISTS centinela_app.simulaciones (
    id uuid PRIMARY KEY, archivado_en timestamptz NOT NULL DEFAULT now(), contenido jsonb NOT NULL
);
