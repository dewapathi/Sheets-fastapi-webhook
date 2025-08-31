import re
from typing import Dict, Iterable, List, Sequence, Set
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

def snake_case(name: str) -> str:
    name = re.sub(r"[^\w]+", "_", name.strip())
    name = re.sub(r"_{2,}", "_", name)
    return name.strip("_").lower()

def get_engine(db_url: str) -> Engine:
    return create_engine(db_url, pool_pre_ping=True)

def ensure_table(engine: Engine, table: str, key_cols: Sequence[str], sample_row: Dict[str, str]) -> None:
    cols = [snake_case(c) for c in sample_row.keys()]
    key_cols = [snake_case(k) for k in (key_cols or ["row_number"])]

    col_defs = []
    for c in cols:
        null_str = "NOT NULL" if c in key_cols else "NULL"
        col_defs.append(f"`{c}` VARCHAR(255) {null_str}")
    pk = ", ".join(f"`{c}`" for c in key_cols)

    ddl = f"""
    CREATE TABLE IF NOT EXISTS `{table}` (
      {", ".join(col_defs)},
      UNIQUE KEY `uniq_key` ({pk})
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """
    with engine.begin() as conn:
        conn.execute(text(ddl))

def _existing_columns(engine: Engine, table: str) -> Set[str]:
    sql = """
    SELECT COLUMN_NAME
    FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table
    """
    with engine.begin() as conn:
        rows = conn.execute(text(sql), {"table": table}).fetchall()
    return {row[0].lower() for row in rows}

def ensure_columns(engine: Engine, table: str, columns: Iterable[str]) -> None:
    wanted = [snake_case(c) for c in columns]
    existing = _existing_columns(engine, table)
    missing = [c for c in wanted if c not in existing]
    if not missing:
        return
    with engine.begin() as conn:
        for c in missing:
            conn.execute(text(f"ALTER TABLE `{table}` ADD COLUMN `{c}` VARCHAR(255) NULL"))

def upsert_rows(engine: Engine, table: str, key_cols: Sequence[str], rows: List[Dict[str, str]]) -> int:
    if not rows:
        return 0

    norm_rows: List[Dict[str, str]] = []
    all_cols = set()
    for r in rows:
        nr = {}
        for k, v in r.items():
            k2 = snake_case(k)
            s = "" if v is None else str(v)
            nr[k2] = s[:255]
            all_cols.add(k2)
        norm_rows.append(nr)

    key_cols = [snake_case(k) for k in (key_cols or ["row_number"])]
    cols = sorted(all_cols)
    update_cols = [c for c in cols if c not in key_cols]

    ensure_table(engine, table, key_cols, norm_rows[0])
    ensure_columns(engine, table, cols)

    placeholders = ", ".join(["%s"] * len(cols))
    set_clause = ", ".join([f"`{c}`=VALUES(`{c}`)" for c in update_cols]) if update_cols else f"`{key_cols[0]}`=`{key_cols[0]}`"
    sql = f"""
    INSERT INTO `{table}` ({", ".join(f"`{c}`" for c in cols)})
    VALUES ({placeholders})
    ON DUPLICATE KEY UPDATE {set_clause};
    """

    data = [tuple(r.get(c, "") for c in cols) for r in norm_rows]

    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.executemany(sql, data)
        affected = cur.rowcount
        raw.commit()
        cur.close()
    finally:
        raw.close()
    return affected
