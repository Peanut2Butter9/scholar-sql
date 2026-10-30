"""SQL guardrails: decide whether LLM-written SQL may run, before it reaches the database.

Allowlist, not denylist. The SQL must parse, be exactly one read-only query (SELECT, WITH ... SELECT,
UNION / INTERSECT / EXCEPT), read only the tables in schema.sql, and call no blocked function.
A LIMIT is added, or lowered, to MAX_ROWS. src/db.py enforces read-only access again at execution
time, so a gap here cannot change data.

The error message goes back to the LLM for a repair, so it says what to fix.
"""
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

import db

WRITE_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter, exp.TruncateTable,
               exp.Pragma, exp.Attach, exp.Detach, exp.Command, exp.Transaction, exp.Commit, exp.Rollback,
               exp.Copy, exp.LoadData, exp.Into)


@dataclass
class Verdict:
    ok: bool
    sql: str = ""                 # SQL yang dijalankan (LIMIT sudah diterapkan); kosong jika diblokir
    error: str = ""               # alasan diblokir
    tables: list[str] = field(default_factory=list)


def validate(sql, allowed_tables=None, max_rows=db.MAX_ROWS):
    allowed = {t.lower() for t in (allowed_tables or db.table_names())}
    if not (sql or "").strip():
        return Verdict(False, error="empty SQL")
    try:
        trees = [t for t in sqlglot.parse(sql, read="sqlite") if t is not None]
    except sqlglot.errors.ParseError as e:
        return Verdict(False, error=f"SQL does not parse: {str(e).splitlines()[0]}")
    if len(trees) != 1:
        return Verdict(False, error=f"write exactly one statement, not {len(trees)}")
    tree = trees[0]
    if not isinstance(tree, exp.Query):
        return Verdict(False, error=f"only SELECT queries are allowed, not {tree.key.upper()}")
    bad = next(tree.find_all(*WRITE_NODES), None)
    if bad is not None:
        return Verdict(False, error=f"{bad.key.upper()} is not allowed; only read with SELECT")

    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    tables = set()
    for t in tree.find_all(exp.Table):
        if not isinstance(t.this, exp.Identifier):
            return Verdict(False, error=f"table-valued functions are not allowed: {t.this.sql('sqlite')}")
        if t.db and t.db.lower() != "main":
            return Verdict(False, error=f"only the main database is allowed, not '{t.db}'")
        tables.add(t.name.lower())
    unknown = sorted(tables - ctes - allowed)
    if unknown:
        return Verdict(False, error=f"unknown table(s): {', '.join(unknown)}. Tables: {', '.join(sorted(allowed))}")
    names = {f.name for f in tree.find_all(exp.Anonymous)}
    if next(tree.find_all(exp.CurrentVersion), None) is not None:   # sqlglot membaca sqlite_version() sebagai CurrentVersion
        names.add("sqlite_version")
    blocked = sorted({n.lower() for n in names if db.is_blocked_function(n)})
    if blocked:
        return Verdict(False, error=f"function(s) not allowed: {', '.join(blocked)}")

    limit = tree.args.get("limit")
    n = limit.expression if limit is not None else None
    if not (isinstance(n, exp.Literal) and n.is_int and int(n.name) <= max_rows):
        tree = tree.limit(max_rows)
    return Verdict(True, sql=tree.sql(dialect="sqlite"), tables=sorted(tables - ctes))
