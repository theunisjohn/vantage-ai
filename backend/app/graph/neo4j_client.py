from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from neo4j import AsyncDriver, AsyncGraphDatabase

from ..core.config import get_settings
from ..core.logger import get_logger
from ..orm.models.documents import Classification

logger = get_logger("GRAPH/NEO4J")


_CLASSIFICATION_ORDER: list[Classification] = [
    Classification.UNCLASSIFIED,
    Classification.INTERNAL,
    Classification.CONFIDENTIAL,
    Classification.SECRET,
    Classification.TOP_SECRET,
]


def _allowed_classifications(max_classification: str | None) -> list[str]:
    """Classifications readable by a caller whose ceiling is
    ``max_classification`` — every level at or below it.

    The ceiling is the caller's **group** classification (the
    ``max_classification`` claim, max of ``group.classification_level`` across
    their groups) — the same value that drives the Postgres RLS policies on
    ``runtime.chunks`` / ``documents``. It is deliberately *not* the role
    ``clearance_level``: that is an RBAC tier (Admin/ML Engineer/Data
    Engineer/Consumer) governing which console surfaces and APIs a user may
    reach, and has no bearing on the sensitivity of data they may read.
    Unknown/missing values fail closed to UNCLASSIFIED.
    """
    level = (max_classification or "").strip().upper()
    try:
        max_rank = _CLASSIFICATION_ORDER.index(Classification(level))
    except ValueError:
        max_rank = 0
    return [c.value for c in _CLASSIFICATION_ORDER[: max_rank + 1]]


_LABEL_RE = re.compile(r"[^A-Z0-9_]")
_TYPED_LABEL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_TYPED_EDGE_RE = re.compile(r"^[A-Z_][A-Z0-9_]*$")


def sanitize_predicate(raw: str) -> str:
    upper = (raw or "").strip().upper().replace(" ", "_").replace("-", "_")
    cleaned = _LABEL_RE.sub("", upper)
    return cleaned or "RELATED_TO"


def _check_label(label: str) -> str:
    """Reject anything that isn't a safe Cypher identifier.

    Labels are interpolated into Cypher (Neo4j has no parameter binding for
    labels/relationship types), so the regex match is the security boundary.
    """
    if not _TYPED_LABEL_RE.match(label):
        raise ValueError(f"Refusing to use unsafe Cypher label {label!r}")
    return label


def _check_edge(edge: str) -> str:
    if not _TYPED_EDGE_RE.match(edge):
        raise ValueError(f"Refusing to use unsafe Cypher edge type {edge!r}")
    return edge


def _jsonable_props(props: dict[str, Any]) -> dict[str, Any]:
    """Coerce row values to Neo4j-storable scalars.

    Neo4j accepts str/int/float/bool/None and lists of those. We stringify
    anything else (datetime, Decimal, UUID) so a malformed row never blocks
    the whole ingestion.
    """
    import datetime as _dt
    import decimal as _dec

    out: dict[str, Any] = {}
    for k, v in props.items():
        if v is None or isinstance(v, (str, int, float, bool)):
            out[k] = v
        elif isinstance(v, _dt.date):  # covers datetime too
            out[k] = v.isoformat()
        elif isinstance(v, _dec.Decimal):
            out[k] = float(v)
        else:
            out[k] = str(v)
    return out


def assertion_id_for(head_id: str, predicate: str, tail_id: str, doc_id: uuid.UUID) -> str:
    payload = f"{head_id}|{predicate}|{tail_id}|{doc_id}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


@dataclass
class AccessContext:
    # Highest data classification the caller may read = max
    # ``group.classification_level`` across their groups. Distinct from the
    # role ``clearance_level``, which gates console/API surfaces and never
    # widens data visibility. Defaults to UNCLASSIFIED (fail closed).
    max_classification: str = Classification.UNCLASSIFIED.value
    is_admin: bool = False
    # Document collections granted to the caller's groups. Every read query
    # filters on these — **no grants means no rows** (there is deliberately
    # no 'no grants = everything' fallback). Admin surfaces bypass, like
    # they do for run_cypher.
    collection_ids: list[str] = field(default_factory=list)

    def allowed_classifications(self) -> list[str]:
        return _allowed_classifications(self.max_classification)

    def granted_collections(self) -> list[str] | None:
        """None = unrestricted (admin surfaces); a list — possibly empty,
        matching nothing — otherwise."""
        return None if self.is_admin else list(self.collection_ids)


class Neo4jClient:
    def __init__(self, driver: AsyncDriver, database: str) -> None:
        self._driver = driver
        self._database = database
        self._constraints_ready = False

    async def close(self) -> None:
        await self._driver.close()

    async def ensure_constraints(self) -> None:
        if self._constraints_ready:
            return
        statements = [
            "CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE",
            "CREATE CONSTRAINT document_id IF NOT EXISTS FOR (n:Document) REQUIRE n.id IS UNIQUE",
            "CREATE CONSTRAINT assertion_id IF NOT EXISTS FOR (n:Assertion) REQUIRE n.id IS UNIQUE",
            "CREATE INDEX entity_canonical IF NOT EXISTS FOR (n:Entity) ON (n.canonical_name)",
            "CREATE INDEX doc_classification IF NOT EXISTS FOR (n:Document) ON (n.classification)",
            "CREATE INDEX assert_class IF NOT EXISTS FOR (n:Assertion) ON (n.classification)",
            "CREATE INDEX doc_collection IF NOT EXISTS FOR (n:Document) ON (n.collection_id)",
            "CREATE INDEX assert_collection IF NOT EXISTS FOR (n:Assertion) ON (n.collection_id)",
        ]
        async with self._driver.session(database=self._database) as session:
            for stmt in statements:
                await session.run(stmt)
        self._constraints_ready = True
        logger.log("Neo4j constraints + indexes ensured")

    # ------------------------------------------------------------------
    # Writes — governance attributes are required, not optional
    # ------------------------------------------------------------------

    async def upsert_document(
        self,
        *,
        doc_id: uuid.UUID,
        source_uri: str,
        data_source_id: uuid.UUID | None,
        doc_type: str,
        classification: Classification,
        collection_id: uuid.UUID | None = None,
    ) -> None:
        query = """
        MERGE (d:Document {id: $id})
        ON CREATE SET d.source_uri=$source_uri, d.data_source_id=$data_source_id,
                      d.doc_type=$doc_type, d.classification=$classification,
                      d.collection_id=$collection_id,
                      d.created_at=timestamp()
        ON MATCH  SET d.source_uri=$source_uri, d.data_source_id=$data_source_id,
                      d.doc_type=$doc_type, d.classification=$classification,
                      d.collection_id=$collection_id
        """
        async with self._driver.session(database=self._database) as session:
            await session.run(
                query,
                id=str(doc_id),
                source_uri=source_uri,
                data_source_id=str(data_source_id) if data_source_id else None,
                doc_type=doc_type,
                classification=classification.value,
                collection_id=str(collection_id) if collection_id else None,
            )

    async def upsert_entity(
        self,
        *,
        canonical_id: str,
        canonical_name: str,
        type_: str,
        aliases: list[str],
    ) -> None:
        # Append-then-dedupe via index filter; APOC not required.
        query = """
        MERGE (e:Entity {id: $id})
        ON CREATE SET e.canonical_name=$name, e.type=$type, e.aliases=$aliases,
                      e.created_at=timestamp()
        ON MATCH  SET e.aliases = coalesce(e.aliases,[]) + $aliases
        WITH e
        SET e.aliases = [i IN range(0, size(e.aliases)-1)
                         WHERE NOT e.aliases[i] IN e.aliases[0..i] | e.aliases[i]]
        """
        async with self._driver.session(database=self._database) as session:
            await session.run(
                query,
                id=canonical_id,
                name=canonical_name,
                type=type_,
                aliases=aliases,
            )

    async def upsert_mention(
        self,
        *,
        entity_canonical_id: str,
        document_id: uuid.UUID,
        confidence: float,
    ) -> None:
        query = """
        MATCH (e:Entity {id: $entity_id}), (d:Document {id: $doc_id})
        MERGE (e)-[m:MENTIONED_IN]->(d)
        ON CREATE SET m.confidence=$confidence, m.created_at=timestamp()
        ON MATCH  SET m.confidence = CASE WHEN $confidence > coalesce(m.confidence, 0)
                                          THEN $confidence ELSE m.confidence END
        """
        async with self._driver.session(database=self._database) as session:
            await session.run(
                query,
                entity_id=entity_canonical_id,
                doc_id=str(document_id),
                confidence=float(confidence),
            )

    async def upsert_assertion(
        self,
        *,
        head_id: str,
        tail_id: str,
        predicate: str,
        source_document_id: uuid.UUID,
        confidence: float,
        classification: Classification,
        collection_id: uuid.UUID | None = None,
    ) -> str:
        predicate_clean = sanitize_predicate(predicate)
        aid = assertion_id_for(head_id, predicate_clean, tail_id, source_document_id)
        query = """
        MATCH (h:Entity {id:$head}), (t:Entity {id:$tail}), (d:Document {id:$doc_id})
        MERGE (a:Assertion {id:$assertion_id})
        ON CREATE SET a.predicate=$predicate, a.confidence=$conf,
                      a.classification=$classification,
                      a.collection_id=$collection_id,
                      a.extracted_at=timestamp()
        ON MATCH  SET a.confidence = CASE WHEN $conf > coalesce(a.confidence, 0)
                                          THEN $conf ELSE a.confidence END,
                      a.collection_id=$collection_id
        MERGE (h)-[:HAS_SUBJECT]->(a)
        MERGE (a)-[:HAS_OBJECT]->(t)
        MERGE (a)-[:EVIDENCED_BY]->(d)
        """
        async with self._driver.session(database=self._database) as session:
            await session.run(
                query,
                head=head_id,
                tail=tail_id,
                doc_id=str(source_document_id),
                assertion_id=aid,
                predicate=predicate_clean,
                conf=float(confidence),
                classification=classification.value,
                collection_id=str(collection_id) if collection_id else None,
            )
        return aid

    async def delete_documents(self, doc_ids: list[uuid.UUID]) -> None:
        """Purge the graph footprint of deleted documents so a re-ingest
        rebuilds the KG instead of accumulating stale nodes.

        Removes, per document: the ``:Document`` node (with its MENTIONED_IN /
        EVIDENCED_BY / FROM_SOURCE edges), every ``:Assertion`` evidenced by it
        (assertion ids are doc-scoped, so an assertion never outlives its
        document), and any ``:Entity`` that is left without a single mention
        or assertion afterwards. Typed (tabular) nodes are NOT removed — they
        merge on stable row ids and are replaced in place by their consumer.
        """
        if not doc_ids:
            return
        ids = [str(d) for d in doc_ids]

        # Entities touched by these documents — checked for orphaning after
        # the assertions and documents are gone. Collected first because the
        # relationships that reach them are about to be deleted.
        collect_entities = """
        UNWIND $ids AS did
        MATCH (d:Document {id: did})
        OPTIONAL MATCH (e:Entity)-[:MENTIONED_IN]->(d)
        OPTIONAL MATCH (a:Assertion)-[:EVIDENCED_BY]->(d)
        OPTIONAL MATCH (h:Entity)-[:HAS_SUBJECT]->(a)
        OPTIONAL MATCH (a)-[:HAS_OBJECT]->(t:Entity)
        WITH collect(DISTINCT e.id) + collect(DISTINCT h.id) + collect(DISTINCT t.id) AS eids
        RETURN [x IN eids WHERE x IS NOT NULL] AS entity_ids
        """
        delete_assertions = """
        UNWIND $ids AS did
        MATCH (a:Assertion)-[:EVIDENCED_BY]->(:Document {id: did})
        DETACH DELETE a
        """
        delete_docs = """
        UNWIND $ids AS did
        MATCH (d:Document {id: did})
        DETACH DELETE d
        """
        delete_orphaned_entities = """
        UNWIND $entity_ids AS eid
        MATCH (e:Entity {id: eid})
        WHERE NOT (e)-[:MENTIONED_IN]->(:Document)
          AND NOT (e)-[:HAS_SUBJECT]->(:Assertion)
          AND NOT (:Assertion)-[:HAS_OBJECT]->(e)
        DETACH DELETE e
        """
        async with self._driver.session(database=self._database) as session:
            result = await session.run(collect_entities, ids=ids)
            record = await result.single()
            entity_ids = list(record["entity_ids"]) if record else []
            await session.run(delete_assertions, ids=ids)
            await session.run(delete_docs, ids=ids)
            if entity_ids:
                await session.run(delete_orphaned_entities, entity_ids=entity_ids)
        logger.log(
            f"purged {len(ids)} document(s) from graph; "
            f"{len(entity_ids)} entity id(s) checked for orphaning"
        )

    # ------------------------------------------------------------------
    # Structured (tabular) graph — typed labels and typed edges.
    # Used by the ``tabular`` ingestion pipeline; coexists with the
    # assertion model above without overlap.
    # ------------------------------------------------------------------

    async def ensure_typed_constraint(self, label: str) -> None:
        """Create a uniqueness constraint on (:Label).id, idempotent."""
        safe = _check_label(label)
        stmt = (
            f"CREATE CONSTRAINT typed_{safe.lower()}_id IF NOT EXISTS "
            f"FOR (n:{safe}) REQUIRE n.id IS UNIQUE"
        )
        async with self._driver.session(database=self._database) as session:
            await session.run(stmt)

    async def upsert_typed_node(
        self,
        *,
        label: str,
        node_id: str,
        properties: dict[str, Any],
        data_source_id: uuid.UUID,
        document_id: uuid.UUID,
        classification: Classification,
        collection_id: uuid.UUID | None = None,
    ) -> None:
        safe_label = _check_label(label)
        query = f"""
        MERGE (n:{safe_label} {{id: $id}})
        ON CREATE SET n += $props,
                      n.data_source_id=$data_source_id,
                      n.classification=$classification,
                      n.collection_id=$collection_id,
                      n.created_at=timestamp()
        ON MATCH  SET n += $props,
                      n.data_source_id=$data_source_id,
                      n.classification=$classification,
                      n.collection_id=$collection_id
        WITH n
        MATCH (d:Document {{id: $doc_id}})
        MERGE (n)-[:FROM_SOURCE]->(d)
        """
        async with self._driver.session(database=self._database) as session:
            await session.run(
                query,
                id=node_id,
                props=_jsonable_props(properties),
                data_source_id=str(data_source_id),
                doc_id=str(document_id),
                classification=classification.value,
                collection_id=str(collection_id) if collection_id else None,
            )

    async def upsert_typed_edge(
        self,
        *,
        head_label: str,
        head_id: str,
        edge_type: str,
        tail_label: str,
        tail_id: str,
        properties: dict[str, Any],
        data_source_id: uuid.UUID,
        document_id: uuid.UUID,
        classification: Classification,
        collection_id: uuid.UUID | None = None,
    ) -> None:
        safe_head = _check_label(head_label)
        safe_tail = _check_label(tail_label)
        safe_edge = _check_edge(edge_type)
        query = f"""
        MATCH (h:{safe_head} {{id: $head}})
        MATCH (t:{safe_tail} {{id: $tail}})
        MERGE (h)-[r:{safe_edge}]->(t)
        ON CREATE SET r += $props,
                      r.data_source_id=$data_source_id,
                      r.source_document_id=$doc_id,
                      r.classification=$classification,
                      r.collection_id=$collection_id,
                      r.created_at=timestamp()
        ON MATCH  SET r += $props,
                      r.data_source_id=$data_source_id,
                      r.source_document_id=$doc_id,
                      r.classification=$classification,
                      r.collection_id=$collection_id
        """
        async with self._driver.session(database=self._database) as session:
            await session.run(
                query,
                head=head_id,
                tail=tail_id,
                props=_jsonable_props(properties),
                data_source_id=str(data_source_id),
                doc_id=str(document_id),
                classification=classification.value,
                collection_id=str(collection_id) if collection_id else None,
            )

    # ------------------------------------------------------------------
    # Governed reads — every method demands an AccessContext
    # ------------------------------------------------------------------

    @staticmethod
    def _require_access(access: AccessContext | None) -> AccessContext:
        if access is None:
            raise PermissionError("Graph reads require an AccessContext")
        return access

    @staticmethod
    def _effective_collections(
        access: AccessContext, narrowed: list[str] | None,
    ) -> list[str] | None:
        """Combine the caller's collection grants with a method's optional
        narrowing filter. None = emit no clause (admin surfaces); a list —
        possibly empty, matching nothing — otherwise. Narrowing can only
        shrink the granted set, never widen it."""
        granted = access.granted_collections()
        if granted is None:
            return narrowed
        if narrowed:
            allowed = set(granted)
            return [c for c in narrowed if c in allowed]
        return granted

    async def get_entities_for_document(
        self,
        document_id: uuid.UUID,
        *,
        access: AccessContext,
        collection_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        access = self._require_access(access)
        coll = self._effective_collections(access, collection_ids)
        coll_clause = (
            "AND d.collection_id IN $collection_ids" if coll is not None else ""
        )
        query = f"""
        MATCH (d:Document {{id:$doc_id}})
        WHERE d.classification IN $allowed_classifications
        {coll_clause}
        MATCH (e:Entity)-[m:MENTIONED_IN]->(d)
        RETURN e.id AS canonical_id,
               e.canonical_name AS canonical_name,
               e.type AS type,
               e.aliases AS aliases,
               collect(DISTINCT d.id) AS document_ids,
               max(m.confidence) AS confidence
        """
        params: dict[str, Any] = {
            "doc_id": str(document_id),
            "allowed_classifications": access.allowed_classifications(),
        }
        if coll is not None:
            params["collection_ids"] = coll
        async with self._driver.session(database=self._database) as session:
            result = await session.run(query, **params)
            return [dict(record) async for record in result]

    async def neighbors(
        self,
        canonical_id: str,
        *,
        access: AccessContext,
        data_source_id: uuid.UUID | str | None = None,
        collection_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        access = self._require_access(access)
        # Build the per-Document filter clause. Both filters are optional and
        # combine; the leading keyword is WHERE, extra predicates use AND.
        coll = self._effective_collections(access, collection_ids)
        doc_filters: list[str] = []
        if data_source_id is not None:
            doc_filters.append("d.data_source_id = $ds_id")
        if coll is not None:
            doc_filters.append("d.collection_id IN $collection_ids")
        ds_clause = ("WHERE " + " AND ".join(doc_filters)) if doc_filters else ""
        query = f"""
        MATCH (h:Entity {{id:$canonical_id}})-[:HAS_SUBJECT]->(a:Assertion)-[:HAS_OBJECT]->(t:Entity)
        WHERE a.classification IN $allowed_classifications
        MATCH (a)-[:EVIDENCED_BY]->(d:Document)
        {ds_clause}
        RETURN 'OUT' AS direction,
               a.id AS assertion_id,
               a.predicate AS predicate,
               a.confidence AS confidence,
               a.classification AS classification,
               a.extracted_at AS extracted_at,
               d.id AS source_document_id,
               h {{.id, .canonical_name, .type, .aliases}} AS head,
               t {{.id, .canonical_name, .type, .aliases}} AS tail
        UNION
        MATCH (h:Entity)-[:HAS_SUBJECT]->(a:Assertion)-[:HAS_OBJECT]->(t:Entity {{id:$canonical_id}})
        WHERE a.classification IN $allowed_classifications
        MATCH (a)-[:EVIDENCED_BY]->(d:Document)
        {ds_clause}
        RETURN 'IN' AS direction,
               a.id AS assertion_id,
               a.predicate AS predicate,
               a.confidence AS confidence,
               a.classification AS classification,
               a.extracted_at AS extracted_at,
               d.id AS source_document_id,
               h {{.id, .canonical_name, .type, .aliases}} AS head,
               t {{.id, .canonical_name, .type, .aliases}} AS tail
        """
        params: dict[str, Any] = {
            "canonical_id": canonical_id,
            "allowed_classifications": access.allowed_classifications(),
        }
        if data_source_id is not None:
            params["ds_id"] = str(data_source_id)
        if coll is not None:
            params["collection_ids"] = coll
        async with self._driver.session(database=self._database) as session:
            result = await session.run(query, **params)
            return [dict(record) async for record in result]

    async def lookup_entities_for_data_source(
        self,
        name: str,
        data_source_id: uuid.UUID | str,
        *,
        access: AccessContext,
        limit: int = 10,
        collection_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Find entities by name fragment within a single datasource's KG.

        Matches against ``canonical_name`` or any alias (case-insensitive).
        """
        access = self._require_access(access)
        coll = self._effective_collections(access, collection_ids)
        coll_clause = "AND d.collection_id IN $collection_ids" if coll is not None else ""
        query = f"""
        MATCH (e:Entity)-[:MENTIONED_IN]->(d:Document)
        WHERE d.data_source_id = $ds_id
          AND d.classification IN $allowed_classifications
          {coll_clause}
          AND (toLower(e.canonical_name) CONTAINS toLower($name)
               OR ANY(a IN coalesce(e.aliases,[]) WHERE toLower(a) CONTAINS toLower($name)))
        RETURN DISTINCT e.id AS canonical_id,
                        e.canonical_name AS canonical_name,
                        e.type AS type,
                        e.aliases AS aliases
        LIMIT $limit
        """
        params: dict[str, Any] = {
            "ds_id": str(data_source_id),
            "name": name,
            "allowed_classifications": access.allowed_classifications(),
            "limit": int(limit),
        }
        if coll is not None:
            params["collection_ids"] = coll
        async with self._driver.session(database=self._database) as session:
            result = await session.run(query, **params)
            return [dict(record) async for record in result]

    async def list_entity_types_for_data_source(
        self,
        data_source_id: uuid.UUID | str,
        *,
        access: AccessContext,
        collection_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Return the distinct entity types present in a datasource's KG with
        a count each — so the agent can answer 'what kinds of things are in
        here?' and pick a valid type for list_entities_by_type."""
        access = self._require_access(access)
        coll = self._effective_collections(access, collection_ids)
        coll_clause = "AND d.collection_id IN $collection_ids" if coll is not None else ""
        query = f"""
        MATCH (e:Entity)-[:MENTIONED_IN]->(d:Document)
        WHERE d.data_source_id = $ds_id
          AND d.classification IN $allowed_classifications
          {coll_clause}
        RETURN e.type AS type, count(DISTINCT e) AS count
        ORDER BY count DESC
        """
        params: dict[str, Any] = {
            "ds_id": str(data_source_id),
            "allowed_classifications": access.allowed_classifications(),
        }
        if coll is not None:
            params["collection_ids"] = coll
        async with self._driver.session(database=self._database) as session:
            result = await session.run(query, **params)
            return [dict(record) async for record in result]

    async def list_entities_by_type(
        self,
        entity_type: str,
        data_source_id: uuid.UUID | str,
        *,
        access: AccessContext,
        limit: int = 50,
        collection_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """List entities of a given type within a datasource's KG, governance-
        filtered. Backs 'show all suppliers / customers / …' — the enumeration
        case that name-lookup can't serve. Type match is case-insensitive."""
        access = self._require_access(access)
        coll = self._effective_collections(access, collection_ids)
        coll_clause = "AND d.collection_id IN $collection_ids" if coll is not None else ""
        query = f"""
        MATCH (e:Entity)-[:MENTIONED_IN]->(d:Document)
        WHERE d.data_source_id = $ds_id
          AND d.classification IN $allowed_classifications
          {coll_clause}
          AND toLower(e.type) = toLower($etype)
        RETURN DISTINCT e.id AS canonical_id,
                        e.canonical_name AS canonical_name,
                        e.type AS type,
                        e.aliases AS aliases
        ORDER BY e.canonical_name
        LIMIT $limit
        """
        params: dict[str, Any] = {
            "ds_id": str(data_source_id),
            "etype": entity_type,
            "allowed_classifications": access.allowed_classifications(),
            "limit": int(limit),
        }
        if coll is not None:
            params["collection_ids"] = coll
        async with self._driver.session(database=self._database) as session:
            result = await session.run(query, **params)
            return [dict(record) async for record in result]

    async def documents_for_entity(
        self,
        canonical_id: str,
        data_source_id: uuid.UUID | str,
        *,
        access: AccessContext,
        limit: int = 10,
        collection_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Documents mentioning an entity, scoped to a single datasource."""
        access = self._require_access(access)
        coll = self._effective_collections(access, collection_ids)
        coll_clause = "AND d.collection_id IN $collection_ids" if coll is not None else ""
        query = f"""
        MATCH (e:Entity {{id: $canonical_id}})-[m:MENTIONED_IN]->(d:Document)
        WHERE d.data_source_id = $ds_id
          AND d.classification IN $allowed_classifications
          {coll_clause}
        RETURN d.id AS document_id,
               d.source_uri AS source_uri,
               d.classification AS classification,
               m.confidence AS confidence
        ORDER BY m.confidence DESC
        LIMIT $limit
        """
        params: dict[str, Any] = {
            "canonical_id": canonical_id,
            "ds_id": str(data_source_id),
            "allowed_classifications": access.allowed_classifications(),
            "limit": int(limit),
        }
        if coll is not None:
            params["collection_ids"] = coll
        async with self._driver.session(database=self._database) as session:
            result = await session.run(query, **params)
            return [dict(record) async for record in result]

    async def get_typed_node(
        self,
        *,
        label: str,
        node_id: str,
        access: AccessContext,
        data_source_id: uuid.UUID | str | None = None,
        collection_ids: list[str] | None = None,
    ) -> dict[str, Any] | None:
        """Fetch one tabular-shaped node, governance-filtered.

        Returns ``None`` when the node doesn't exist or is hidden by the
        caller's classification ceiling / collection grants.
        """
        access = self._require_access(access)
        safe_label = _check_label(label)
        ds_clause = "AND n.data_source_id = $ds_id" if data_source_id is not None else ""
        coll = self._effective_collections(access, collection_ids)
        coll_clause = "AND n.collection_id IN $collection_ids" if coll is not None else ""
        query = f"""
        MATCH (n:{safe_label} {{id: $node_id}})
        WHERE n.classification IN $allowed_classifications
        {ds_clause}
        {coll_clause}
        RETURN n {{.*, labels: labels(n)}} AS node
        LIMIT 1
        """
        params: dict[str, Any] = {
            "node_id": node_id,
            "allowed_classifications": access.allowed_classifications(),
        }
        if data_source_id is not None:
            params["ds_id"] = str(data_source_id)
        if coll is not None:
            params["collection_ids"] = coll
        async with self._driver.session(database=self._database) as session:
            result = await session.run(query, **params)
            record = await result.single()
            return dict(record["node"]) if record else None

    async def find_typed_nodes_by_property(
        self,
        *,
        label: str,
        property_name: str,
        value: str,
        access: AccessContext,
        data_source_id: uuid.UUID | str | None = None,
        limit: int = 10,
        collection_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Find tabular-shaped nodes by a non-PK property, case-insensitive
        exact match. Used by the agent's ``tabular_find_nodes`` tool when
        the user references a row by something other than its primary key
        (e.g. "Gamma Wholesale" → Customer.name).

        Both ``label`` and ``property_name`` are interpolated into Cypher,
        so both are validated against the typed-label regex (Neo4j has no
        parameter binding for identifiers).
        """
        access = self._require_access(access)
        safe_label = _check_label(label)
        if not _TYPED_LABEL_RE.match(property_name):
            raise ValueError(f"Refusing to use unsafe Cypher property {property_name!r}")
        ds_clause = "AND n.data_source_id = $ds_id" if data_source_id is not None else ""
        coll = self._effective_collections(access, collection_ids)
        coll_clause = "AND n.collection_id IN $collection_ids" if coll is not None else ""
        query = f"""
        MATCH (n:{safe_label})
        WHERE n.classification IN $allowed_classifications
        {ds_clause}
        {coll_clause}
        AND toLower(toString(n.`{property_name}`)) = toLower($value)
        RETURN n {{.*, labels: labels(n)}} AS node
        LIMIT $limit
        """
        params: dict[str, Any] = {
            "value": value,
            "allowed_classifications": access.allowed_classifications(),
            "limit": max(1, int(limit)),
        }
        if data_source_id is not None:
            params["ds_id"] = str(data_source_id)
        if coll is not None:
            params["collection_ids"] = coll
        async with self._driver.session(database=self._database) as session:
            result = await session.run(query, **params)
            return [dict(record["node"]) async for record in result]

    async def neighbors_typed(
        self,
        *,
        label: str,
        node_id: str,
        access: AccessContext,
        data_source_id: uuid.UUID | str | None = None,
        collection_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Traverse one hop from a tabular-shaped node.

        Filters by classification + workspace, same governance contract as
        :meth:`neighbors`. Tabular edges carry these as properties — there's
        no Assertion node in the middle.
        """
        access = self._require_access(access)
        safe_label = _check_label(label)
        coll = self._effective_collections(access, collection_ids)
        ds_filters: list[str] = []
        if data_source_id is not None:
            ds_filters.append("r.data_source_id = $ds_id")
        if coll is not None:
            ds_filters.append("r.collection_id IN $collection_ids")
        ds_clause = ("AND " + " AND ".join(ds_filters)) if ds_filters else ""
        # Return the full property map for both head and tail nodes (plus
        # their labels) so callers don't have to make a follow-up lookup
        # per neighbor. The agent's typical pattern is "find Customer →
        # traverse to Orders → describe orders", and we want all three
        # steps doable in two Cypher round trips, not 2 + N.
        query = f"""
        MATCH (h:{safe_label} {{id: $node_id}})
        MATCH (h)-[r]->(t)
        WHERE r.classification IN $allowed_classifications
        {ds_clause}
        RETURN 'OUT' AS direction,
               type(r) AS predicate,
               r.classification AS classification,
               r.source_document_id AS source_document_id,
               r.data_source_id AS data_source_id,
               h {{.*, labels: labels(h)}} AS head,
               labels(t) AS tail_labels,
               t {{.*, labels: labels(t)}} AS tail,
               properties(r) AS edge_properties
        UNION
        MATCH (h)-[r]->(t:{safe_label} {{id: $node_id}})
        WHERE r.classification IN $allowed_classifications
        {ds_clause}
        RETURN 'IN' AS direction,
               type(r) AS predicate,
               r.classification AS classification,
               r.source_document_id AS source_document_id,
               r.data_source_id AS data_source_id,
               h {{.*, labels: labels(h)}} AS head,
               labels(t) AS tail_labels,
               t {{.*, labels: labels(t)}} AS tail,
               properties(r) AS edge_properties
        """
        params: dict[str, Any] = {
            "node_id": node_id,
            "allowed_classifications": access.allowed_classifications(),
        }
        if data_source_id is not None:
            params["ds_id"] = str(data_source_id)
        if coll is not None:
            params["collection_ids"] = coll
        async with self._driver.session(database=self._database) as session:
            result = await session.run(query, **params)
            return [dict(record) async for record in result]

    async def run_cypher(
        self,
        query: str,
        params: dict[str, Any],
        *,
        access: AccessContext,
    ) -> list[dict[str, Any]]:
        access = self._require_access(access)
        if not access.is_admin:
            raise PermissionError("Arbitrary Cypher is admin-only")
        async with self._driver.session(database=self._database) as session:
            result = await session.run(query, **(params or {}))
            return [dict(record) async for record in result]


# ----------------------------------------------------------------------
# Module-level singleton
# ----------------------------------------------------------------------

_client: Neo4jClient | None = None


async def get_neo4j_client() -> Neo4jClient:
    global _client
    if _client is None:
        settings = get_settings()
        driver = AsyncGraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password),
        )
        _client = Neo4jClient(driver=driver, database=settings.neo4j_database)
        await _client.ensure_constraints()
    return _client


async def close_neo4j_client() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None
