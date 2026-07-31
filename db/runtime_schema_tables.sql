
--
-- Name: classification; Type: TYPE; Schema: runtime; Owner: -
--

CREATE TYPE runtime.classification AS ENUM (
    'UNCLASSIFIED',
    'INTERNAL',
    'CONFIDENTIAL',
    'SECRET',
    'TOP_SECRET'
);


--
-- Name: classification_rank(runtime.classification); Type: FUNCTION; Schema: public; Owner: -
--
-- Lives in public (not runtime/app), so a schema-scoped pg_dump misses it —
-- keep this block when regenerating this file. Must match
-- classification_rank in backend/app/rag/setup.py; the RLS policies at the
-- bottom of this file depend on it.
--

CREATE OR REPLACE FUNCTION public.classification_rank(c runtime.classification)
RETURNS int LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE c
        WHEN 'UNCLASSIFIED'  THEN 0
        WHEN 'INTERNAL'      THEN 1
        WHEN 'CONFIDENTIAL'  THEN 2
        WHEN 'SECRET'        THEN 3
        WHEN 'TOP_SECRET'    THEN 4
    END;
$$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: access_log; Type: TABLE; Schema: runtime; Owner: -
--

CREATE TABLE runtime.access_log (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    security_group text NOT NULL,
    user_identity text NOT NULL,
    query_text text,
    latency_ms integer,
    chunks_returned uuid[],
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: app_log; Type: TABLE; Schema: runtime; Owner: -
--

CREATE TABLE runtime.app_log (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    source character varying(64) NOT NULL,
    level character varying(16) NOT NULL,
    message text NOT NULL,
    document_id uuid,
    run_id uuid,
    workspace_id uuid,
    thread_id uuid,
    data_source_id uuid,
    ingestion_id uuid,
    experiment_id uuid,
    user_id uuid,
    context jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: chat_artifact; Type: TABLE; Schema: runtime; Owner: -
--

CREATE TABLE runtime.chat_artifact (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    user_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    thread_id uuid,
    source character varying(32) NOT NULL,
    filename character varying(255) NOT NULL,
    mime character varying(128) NOT NULL,
    size_bytes bigint DEFAULT '0'::bigint NOT NULL,
    object_key character varying(512) NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: chunks; Type: TABLE; Schema: runtime; Owner: -
--

CREATE TABLE runtime.chunks (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    document_id uuid NOT NULL,
    data_source_id uuid,
    chunk_index integer NOT NULL,
    content text NOT NULL,
    section_title text,
    page_number integer,
    classification runtime.classification DEFAULT 'UNCLASSIFIED'::runtime.classification NOT NULL,
    metadata json,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    embedding public.vector(1536),
    embedding_384 public.vector(384),
    embedding_768 public.vector(768),
    embedding_1024 public.vector(1024),
    embedding_1536 public.vector(1536)
);

ALTER TABLE ONLY runtime.chunks FORCE ROW LEVEL SECURITY;


--
-- Name: document_collections; Type: TABLE; Schema: runtime; Owner: -
--

CREATE TABLE runtime.document_collections (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    collection_name character varying(255) NOT NULL
);


--
-- Name: documents; Type: TABLE; Schema: runtime; Owner: -
--

CREATE TABLE runtime.documents (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    collection uuid,
    data_source_id uuid,
    source_uri text NOT NULL,
    source_hash text NOT NULL,
    doc_type text NOT NULL,
    original_filename text,
    status text DEFAULT 'pending'::text NOT NULL,
    classification runtime.classification DEFAULT 'UNCLASSIFIED'::runtime.classification NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    metadata json,
    ingested_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY runtime.documents FORCE ROW LEVEL SECURITY;


--
-- Name: experiment_thread; Type: TABLE; Schema: runtime; Owner: -
--

CREATE TABLE runtime.experiment_thread (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    label character varying(255) NOT NULL,
    workspace_id uuid NOT NULL,
    user_id uuid,
    last_used timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    last_used_llm_provider_id uuid
);


--
-- Name: experiment_thread_message; Type: TABLE; Schema: runtime; Owner: -
--

CREATE TABLE runtime.experiment_thread_message (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    thread_id uuid NOT NULL,
    role character varying(32),
    content text,
    tool_calls json,
    tool_call_id character varying(128),
    tool_name character varying(255),
    llm_provider_id uuid,
    turn_ord bigint NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    content_enhanced text
);


--
-- Name: ingestion_log; Type: TABLE; Schema: runtime; Owner: -
--

CREATE TABLE runtime.ingestion_log (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    document_id uuid,
    run_id uuid,
    pipeline_id uuid,
    workspace_id uuid,
    pipeline text DEFAULT 'rag'::text NOT NULL,
    step text NOT NULL,
    status text NOT NULL,
    error_message text,
    message text,
    duration_ms integer,
    num_chunks integer,
    embedding_provider_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: thread; Type: TABLE; Schema: runtime; Owner: -
--

CREATE TABLE runtime.thread (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    label character varying(255) NOT NULL,
    workspace_id uuid NOT NULL,
    user_id uuid,
    last_used timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    last_used_llm_provider_id uuid
);


--
-- Name: thread_message; Type: TABLE; Schema: runtime; Owner: -
--

CREATE TABLE runtime.thread_message (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    thread_id uuid NOT NULL,
    role character varying(32) NOT NULL,
    content text DEFAULT ''::text NOT NULL,
    tool_calls json,
    tool_call_id character varying(128),
    tool_name character varying(255),
    llm_provider_id uuid,
    turn_ord bigint DEFAULT '0'::bigint NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    content_enhanced text
);


--
-- Name: thread_stats; Type: TABLE; Schema: runtime; Owner: -
--

CREATE TABLE runtime.thread_stats (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    thread_id uuid NOT NULL,
    assistant_message_id uuid,
    system_message text DEFAULT ''::text NOT NULL,
    user_query text NOT NULL,
    assistant_answer text DEFAULT ''::text NOT NULL,
    retrieval_mode character varying(32),
    tool_calls json,
    chunks_retrieved_vector json,
    chunks_retrieved_bm25 json,
    llm_provider_id uuid,
    tokens_in integer DEFAULT 0 NOT NULL,
    tokens_out integer DEFAULT 0 NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    user_rating integer,
    mlflow_run_id character varying(64),
    mlflow_experiment_id character varying(64),
    elapsed_ms integer,
    retrieval_path character varying(16),
    user_query_enhanced text
);




--
-- Data for Name: document_collections; Type: TABLE DATA; Schema: runtime; Owner: -
--

INSERT INTO runtime.document_collections (id, collection_name) VALUES ('2ba4f234-509a-480d-803c-4fcb02b3361a', 'Default Collection');


--
-- Name: access_log access_log_pkey; Type: CONSTRAINT; Schema: runtime; Owner: -
--

ALTER TABLE ONLY runtime.access_log
    ADD CONSTRAINT access_log_pkey PRIMARY KEY (id);


--
-- Name: app_log app_log_pkey; Type: CONSTRAINT; Schema: runtime; Owner: -
--

ALTER TABLE ONLY runtime.app_log
    ADD CONSTRAINT app_log_pkey PRIMARY KEY (id);


--
-- Name: chat_artifact chat_artifact_pkey; Type: CONSTRAINT; Schema: runtime; Owner: -
--

ALTER TABLE ONLY runtime.chat_artifact
    ADD CONSTRAINT chat_artifact_pkey PRIMARY KEY (id);


--
-- Name: chunks chunks_pkey; Type: CONSTRAINT; Schema: runtime; Owner: -
--

ALTER TABLE ONLY runtime.chunks
    ADD CONSTRAINT chunks_pkey PRIMARY KEY (id);


--
-- Name: document_collections document_collections_pkey; Type: CONSTRAINT; Schema: runtime; Owner: -
--

ALTER TABLE ONLY runtime.document_collections
    ADD CONSTRAINT document_collections_pkey PRIMARY KEY (id);


--
-- Name: documents documents_pkey; Type: CONSTRAINT; Schema: runtime; Owner: -
--

ALTER TABLE ONLY runtime.documents
    ADD CONSTRAINT documents_pkey PRIMARY KEY (id);


--
-- Name: experiment_thread experiment_thread_pkey; Type: CONSTRAINT; Schema: runtime; Owner: -
--

ALTER TABLE ONLY runtime.experiment_thread
    ADD CONSTRAINT experiment_thread_pkey PRIMARY KEY (id);


--
-- Name: ingestion_log ingestion_log_pkey; Type: CONSTRAINT; Schema: runtime; Owner: -
--

ALTER TABLE ONLY runtime.ingestion_log
    ADD CONSTRAINT ingestion_log_pkey PRIMARY KEY (id);


--
-- Name: thread_message thread_message_pkey; Type: CONSTRAINT; Schema: runtime; Owner: -
--

ALTER TABLE ONLY runtime.thread_message
    ADD CONSTRAINT thread_message_pkey PRIMARY KEY (id);


--
-- Name: thread thread_pkey; Type: CONSTRAINT; Schema: runtime; Owner: -
--

ALTER TABLE ONLY runtime.thread
    ADD CONSTRAINT thread_pkey PRIMARY KEY (id);


--
-- Name: thread_stats thread_stats_pkey; Type: CONSTRAINT; Schema: runtime; Owner: -
--

ALTER TABLE ONLY runtime.thread_stats
    ADD CONSTRAINT thread_stats_pkey PRIMARY KEY (id);


--
-- Name: chunks_bm25_idx; Type: INDEX; Schema: runtime; Owner: -
--

CREATE INDEX chunks_bm25_idx ON runtime.chunks USING bm25 (id, content, data_source_id) WITH (key_field=id);


--
-- Name: chunks_data_source_id_idx; Type: INDEX; Schema: runtime; Owner: -
--

CREATE INDEX chunks_data_source_id_idx ON runtime.chunks USING btree (data_source_id);


--
-- Name: chunks_embedding_1024_idx; Type: INDEX; Schema: runtime; Owner: -
--

CREATE INDEX chunks_embedding_1024_idx ON runtime.chunks USING ivfflat (embedding_1024 public.vector_cosine_ops) WITH (lists='100');


--
-- Name: chunks_embedding_1536_idx; Type: INDEX; Schema: runtime; Owner: -
--

CREATE INDEX chunks_embedding_1536_idx ON runtime.chunks USING ivfflat (embedding_1536 public.vector_cosine_ops) WITH (lists='100');


--
-- Name: chunks_embedding_384_idx; Type: INDEX; Schema: runtime; Owner: -
--

CREATE INDEX chunks_embedding_384_idx ON runtime.chunks USING ivfflat (embedding_384 public.vector_cosine_ops) WITH (lists='100');


--
-- Name: chunks_embedding_768_idx; Type: INDEX; Schema: runtime; Owner: -
--

CREATE INDEX chunks_embedding_768_idx ON runtime.chunks USING ivfflat (embedding_768 public.vector_cosine_ops) WITH (lists='100');


--
-- Name: chunks_embedding_idx; Type: INDEX; Schema: runtime; Owner: -
--

CREATE INDEX chunks_embedding_idx ON runtime.chunks USING ivfflat (embedding public.vector_cosine_ops) WITH (lists='100');


--
-- Name: documents_data_source_id_idx; Type: INDEX; Schema: runtime; Owner: -
--

CREATE INDEX documents_data_source_id_idx ON runtime.documents USING btree (data_source_id);


--
-- Name: ix_app_log_created_at; Type: INDEX; Schema: runtime; Owner: -
--

CREATE INDEX ix_app_log_created_at ON runtime.app_log USING btree (created_at);


--
-- Name: ix_app_log_document_id; Type: INDEX; Schema: runtime; Owner: -
--

CREATE INDEX ix_app_log_document_id ON runtime.app_log USING btree (document_id);


--
-- Name: ix_app_log_run_id; Type: INDEX; Schema: runtime; Owner: -
--

CREATE INDEX ix_app_log_run_id ON runtime.app_log USING btree (run_id);


--
-- Name: ix_app_log_thread_id; Type: INDEX; Schema: runtime; Owner: -
--

CREATE INDEX ix_app_log_thread_id ON runtime.app_log USING btree (thread_id);


--
-- Name: ix_app_log_workspace_id; Type: INDEX; Schema: runtime; Owner: -
--

CREATE INDEX ix_app_log_workspace_id ON runtime.app_log USING btree (workspace_id);


--
-- Name: chunks chunk_read_policy; Type: POLICY; Schema: runtime; Owner: -
--

CREATE POLICY chunk_read_policy ON runtime.chunks FOR SELECT USING ((public.classification_rank(classification) <= public.classification_rank((COALESCE(NULLIF(current_setting('app.classification_level'::text, true), ''::text), 'UNCLASSIFIED'::text))::runtime.classification)));


--
-- Name: chunks; Type: ROW SECURITY; Schema: runtime; Owner: -
--

ALTER TABLE runtime.chunks ENABLE ROW LEVEL SECURITY;

--
-- Name: documents doc_read_policy; Type: POLICY; Schema: runtime; Owner: -
--

CREATE POLICY doc_read_policy ON runtime.documents FOR SELECT USING (((public.classification_rank(classification) <= public.classification_rank((COALESCE(NULLIF(current_setting('app.classification_level'::text, true), ''::text), 'UNCLASSIFIED'::text))::runtime.classification)) AND (collection = ANY ((string_to_array(NULLIF(current_setting('app.collection_ids'::text, true), ''::text), ','::text))::uuid[]))));


--
-- Name: documents; Type: ROW SECURITY; Schema: runtime; Owner: -
--

ALTER TABLE runtime.documents ENABLE ROW LEVEL SECURITY;
