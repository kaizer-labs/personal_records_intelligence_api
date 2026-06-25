# Backlog

## Deferred Tasks

### Add Foreign Key Constraints And Migration Plan For Core DuckDB Relationships
- Status: Deferred
- Priority: Later / hardening
- Why:
  The current DuckDB schema uses primary keys and unique constraints, but it does not enforce referential integrity with database-level foreign keys. Relationship cleanup is handled in repository code today, which is workable for an MVP but leaves room for orphan rows and weaker data integrity over time.
- Scope:
  Add a migration plan and staged rollout for foreign keys covering the main relationship chains:
  `documents -> folders`, `chunks -> documents`, `chunk_embeddings -> chunks`, `chat_messages -> chat_conversations`, `bookmark_import_items -> bookmark_import_runs`, `bookmark_import_items -> bookmark_sources`, `web_snapshots -> bookmark_sources`, and the audit/query tables that point back to documents or query runs.
- Notes:
  Start with orphan-row detection and cleanup checks before enabling constraints, then apply the foreign keys in a safe migration order.
