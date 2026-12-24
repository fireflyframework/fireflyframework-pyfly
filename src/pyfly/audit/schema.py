# Copyright 2026 Firefly Software Foundation
# SPDX-License-Identifier: Apache-2.0
"""Migration-owner DDL for audit mutation guards. Privileged owners can still disable these guards."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from pyfly.audit.ports import AuditError
from pyfly.data.transaction import infrastructure_unit


def mutation_guard_ddl(dialect: str) -> tuple[str, ...]:
    """DDL for a migration owner; only fixed framework identifiers are interpolated."""
    if dialect == "sqlite":
        return tuple(
            f"CREATE TRIGGER IF NOT EXISTS pyfly_audit_entries_no_{operation.lower()} "
            f"BEFORE {operation} ON pyfly_audit_entries BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END"
            for operation in ("UPDATE", "DELETE")
        ) + (
            "CREATE TRIGGER IF NOT EXISTS pyfly_audit_entries_no_replace BEFORE INSERT ON pyfly_audit_entries "
            "WHEN EXISTS (SELECT 1 FROM pyfly_audit_entries WHERE chain_id=NEW.chain_id "
            "AND (sequence=NEW.sequence OR event_id=NEW.event_id)) "
            "BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END",
        )
    if dialect == "postgresql":
        return (
            "CREATE OR REPLACE FUNCTION pyfly_audit_reject_mutation() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'audit is append-only'; END; $$",
            "CREATE OR REPLACE TRIGGER pyfly_audit_entries_no_mutation BEFORE UPDATE OR DELETE "
            "ON pyfly_audit_entries FOR EACH ROW EXECUTE FUNCTION pyfly_audit_reject_mutation()",
            "CREATE OR REPLACE TRIGGER pyfly_audit_entries_no_truncate BEFORE TRUNCATE "
            "ON pyfly_audit_entries FOR EACH STATEMENT EXECUTE FUNCTION pyfly_audit_reject_mutation()",
        )
    raise AuditError("Audit journal supports SQLite and PostgreSQL only")


async def ensure_mutation_guards(datasource: object, dialect: str, *, create: bool) -> None:
    """Make sure the journal's table refuses changes; with *create*, install the guards that are missing.

    PostgreSQL does not let two transactions replace one function or trigger at once, and processes start together:
    one installs the guards while the others wait for its lock, and then find them."""
    async with infrastructure_unit(datasource) as session:
        if create and not await _guarded(session, dialect):
            if dialect == "postgresql":
                await session.execute(
                    text("SELECT pg_advisory_xact_lock(hashtextextended(:name, 0))"), {"name": "pyfly_audit_guards"}
                )
            if dialect != "postgresql" or not await _guarded(session, dialect):
                for statement in mutation_guard_ddl(dialect):
                    await session.execute(text(statement))
        if not await _guarded(session, dialect):
            raise AuditError("Audit mutation guards are missing; apply the audit schema migration")


async def _guarded(session: Any, dialect: str) -> bool:
    """Whether every guard is there and enabled."""
    if dialect == "sqlite":
        rows = await session.execute(
            text("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='pyfly_audit_entries'")
        )
        required = {
            "pyfly_audit_entries_no_update",
            "pyfly_audit_entries_no_delete",
            "pyfly_audit_entries_no_replace",
        }
    else:
        rows = await session.execute(
            text(
                "SELECT tgname FROM pg_trigger WHERE tgrelid='pyfly_audit_entries'::regclass "
                "AND tgenabled IN ('O','A') AND NOT tgisinternal"
            )
        )
        required = {"pyfly_audit_entries_no_mutation", "pyfly_audit_entries_no_truncate"}
    return required.issubset({row[0] for row in rows})
