CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
DO $$
BEGIN
    IF (SELECT extnamespace::regnamespace::text FROM pg_extension WHERE extname = 'vector') <> 'public' THEN
        ALTER EXTENSION vector SET SCHEMA public;
    END IF;
END $$;
CREATE SCHEMA IF NOT EXISTS centinela_conocimiento;

CREATE TABLE IF NOT EXISTS centinela_conocimiento.indice (
    id integer PRIMARY KEY CHECK (id = 1),
    perfil text NOT NULL,
    dimensiones integer NOT NULL CHECK (dimensiones = 384),
    catalogo_sha256 text NOT NULL,
    contenido_sha256 text NOT NULL,
    fragmentos integer NOT NULL CHECK (fragmentos > 0),
    actualizado_en timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS centinela_conocimiento.fragmentos (
    chunk_id text NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    codigo text NOT NULL,
    vigente_desde date NOT NULL,
    modulos text[] NOT NULL,
    huella text NOT NULL,
    fragmento jsonb NOT NULL,
    embedding public.vector(384) NOT NULL CHECK (public.vector_norm(embedding) > 0),
    PRIMARY KEY (chunk_id, version)
);
CREATE INDEX IF NOT EXISTS politicas_embedding_hnsw
    ON centinela_conocimiento.fragmentos USING hnsw (embedding public.vector_cosine_ops);
CREATE INDEX IF NOT EXISTS politicas_documento_version
    ON centinela_conocimiento.fragmentos (codigo, version, vigente_desde);
CREATE INDEX IF NOT EXISTS politicas_modulos
    ON centinela_conocimiento.fragmentos USING gin (modulos);

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'centinela_ro') THEN
        GRANT USAGE ON SCHEMA centinela_conocimiento TO centinela_ro;
        GRANT SELECT ON ALL TABLES IN SCHEMA centinela_conocimiento TO centinela_ro;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'centinela_app') THEN
        GRANT USAGE ON SCHEMA centinela_conocimiento TO centinela_app;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA centinela_conocimiento TO centinela_app;
    END IF;
END $$;
