"""Mixin du domaine MCP : database sql."""

from __future__ import annotations

import logging

from ankidraft.services.ai.mcp_tools._dependencies import (
    db,
    re,
    sqlite3,
)

logger = logging.getLogger(__name__)

_SQL_START_RE = re.compile(r"^\s*(SELECT|WITH)\b", re.IGNORECASE)

_SQL_SENSITIVE_COLUMN_RE = re.compile(
    r"(api[_-]?key|secret|password|passwd|credential|bearer|auth[_-]?token|access[_-]?token|private[_-]?key)",
    re.IGNORECASE,
)

_SQL_SENSITIVE_TABLES = frozenset(
    {
        "llm_configs",
        "app_settings",
        "settings",
        "settingmodel",
        "sqlite_master",
        "sqlite_temp_master",
        "sqlite_schema",
        "sqlite_temp_schema",
    }
)

_SQL_AUTHORIZED_ACTIONS = frozenset(
    {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
        sqlite3.SQLITE_RECURSIVE,
    }
)


def _prepare_peewee_sql_query(sql_query: str) -> tuple[str, bool]:
    """Retire les commentaires sans altérer les littéraux et repère les instructions multiples."""
    cleaned: list[str] = []
    separators: list[int] = []
    index = 0

    while index < len(sql_query):
        char = sql_query[index]

        if char in ("'", '"', "`", "["):
            closing = "]" if char == "[" else char
            cleaned.append(char)
            index += 1
            while index < len(sql_query):
                quoted_char = sql_query[index]
                cleaned.append(quoted_char)
                index += 1
                if quoted_char == closing:
                    if closing != "]" and index < len(sql_query) and sql_query[index] == closing:
                        cleaned.append(sql_query[index])
                        index += 1
                    else:
                        break
            continue

        if sql_query.startswith("--", index):
            cleaned.append(" ")
            index += 2
            while index < len(sql_query) and sql_query[index] != "\n":
                index += 1
            continue

        if sql_query.startswith("/*", index):
            cleaned.append(" ")
            comment_end = sql_query.find("*/", index + 2)
            index = len(sql_query) if comment_end == -1 else comment_end + 2
            continue

        if char == ";":
            separators.append(len(cleaned))
        cleaned.append(char)
        index += 1

    sql_clean = "".join(cleaned)
    has_multiple_statements = len(separators) > 1 or (bool(separators) and bool(sql_clean[separators[0] + 1 :].strip()))
    return sql_clean.strip(), has_multiple_statements


def _sql_authorizer(action: int, arg1: str | None, arg2: str | None, db_name: str | None, source: str | None) -> int:
    """Authorizer SQLite : n'autorise que la lecture et refuse les secrets/colonnes sensibles."""
    if action == sqlite3.SQLITE_READ:
        if arg1 and str(arg1).lower() in _SQL_SENSITIVE_TABLES:
            return sqlite3.SQLITE_DENY
        if arg2 and _SQL_SENSITIVE_COLUMN_RE.search(str(arg2)):
            return sqlite3.SQLITE_DENY
    if action in _SQL_AUTHORIZED_ACTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _open_readonly_sqlite() -> sqlite3.Connection | None:
    """Ouvre une connexion SQLite dédiée en lecture seule (mode=ro) si la base est un fichier.

    Renvoie None pour les bases en mémoire (URI ``file:...mode=memory`` des tests) :
    dans ce cas ``query_peewee`` replie sur la connexion partagée + authorizer.
    """
    try:
        from ankidraft.database.base import db

        target = str(db.database)
        if target.startswith("file:"):
            if "mode=memory" in target:
                return None
            uri_path = target.removeprefix("file:").split("?", 1)[0]
        elif target == ":memory:" or not target:
            return None
        else:
            uri_path = target

        conn = sqlite3.connect(f"file:{uri_path}?mode=ro", uri=True)
        conn.set_authorizer(_sql_authorizer)
        return conn
    except Exception as e:
        logger.debug("Ouverture d'une connexion en lecture seule impossible (%s), repli sur connexion partagée.", e)
        return None


class DatabaseSqlMixin:
    """Regroupe les opérations MCP de ce domaine."""

    _ALLOWED_SCHEMA_TABLES = frozenset(
        {
            "deckmodel",
            "notemodel",
            "cardmodel",
            "notetypemodel",
            "noteversionmodel",
            "documentmodel",
            "document_pages",
            "document_chunks",
            "foldermodel",
            "personas",
            "pipelines",
            "pipeline_steps",
            "pipeline_runs",
            "mediamodel",
            "audit_records",
            "embedding_cache",
            "ignored_duplicates",
            "linter_rules",
            "note_chunk_links",
            "persona_folders",
            "persona_versions",
            "python_tool",
            "token_usage",
            "staged_bundles",
            "staged_patches",
        }
    )

    @staticmethod
    def query_peewee(sql_query: str, limit: int = 50, offset: int = 0) -> str:
        """Exécute une requête SQL SELECT en lecture seule avec pagination (limit, offset) sur SQLite."""
        sql_clean, has_multiple_statements = _prepare_peewee_sql_query(sql_query)

        if not sql_clean:
            return "Erreur : requête vide."
        if has_multiple_statements:
            return "Erreur : une seule instruction SQL SELECT est autorisée par mesure de sécurité."
        if not _SQL_START_RE.match(sql_clean):
            return "Erreur : Seules les requêtes SELECT (lecture seule) sont autorisées par mesure de sécurité."

        eff_limit = max(1, min(limit, 100))
        eff_offset = max(0, offset)

        try:
            read_only = _open_readonly_sqlite()
            if read_only is not None:
                try:
                    cursor = read_only.execute(sql_clean)
                    results = cursor.fetchall()
                    columns = [col[0] for col in cursor.description] if cursor.description else []
                finally:
                    read_only.close()
            else:
                connection = db.connection()
                connection.set_authorizer(_sql_authorizer)
                try:
                    cursor = connection.execute(sql_clean)
                    results = cursor.fetchall()
                    columns = [col[0] for col in cursor.description] if cursor.description else []
                finally:
                    connection.set_authorizer(None)

            if not results:
                return "Aucun résultat trouvé."

            total_count = len(results)
            page_slice = results[eff_offset : eff_offset + eff_limit]
            start_num = eff_offset + 1 if total_count > 0 and page_slice else 0
            end_num = min(eff_offset + len(page_slice), total_count)

            formatted_lines = [
                f"📊 Résultats ({start_num} à {end_num} sur {total_count} total, limit={eff_limit}, offset={eff_offset}) :",
                f"Colonnes : {', '.join(columns)}",
            ]
            for row in page_slice:
                formatted_lines.append(f"- {row}")

            remaining = total_count - end_num
            if remaining > 0:
                formatted_lines.append(f"... ({remaining} résultats supplémentaires. Utilise offset={end_num} pour la page suivante)")

            return "\n".join(formatted_lines)
        except sqlite3.DatabaseError as e:
            message = str(e).lower()
            if any(k in message for k in ("prohibited", "not authorized", "authorization", "access to")):
                return "Erreur : accès refusé — seules les requêtes SELECT de données publiques sont autorisées (les clés API et secrets sont protégés)."
            return f"Erreur SQL : {e}"
        except Exception as e:
            return f"Erreur SQL : {e}"

    @classmethod
    def _get_table_schema_data(cls, table_name: str) -> dict:
        """Récupère le schéma complet d'une table métier (colonnes, index, FK, contraintes).

        Args:
            table_name: Nom de la table à introspecter (doit être dans _ALLOWED_SCHEMA_TABLES).

        Returns:
            Dict structuré avec : table_name, columns, indexes, foreign_keys, constraints.

        Raises:
            PermissionError: Si la table n'est pas dans l'allow-list ou est une table système.
            ValueError: Si la table n'existe pas en base.
        """
        table_clean = table_name.strip().lower()

        # Vérification allow-list
        if table_clean not in cls._ALLOWED_SCHEMA_TABLES:
            raise PermissionError(f"Table '{table_name}' non autorisée pour l'introspection de schéma.")

        # Vérification tables système (double protection)
        if table_clean in _SQL_SENSITIVE_TABLES:
            raise PermissionError(f"Table système '{table_name}' interdite.")

        # Ouverture connexion read-only
        read_only = _open_readonly_sqlite()
        if read_only is not None:
            conn = read_only
            should_close = True
            # La connexion read-only a déjà l'authorizer, on le retire temporairement pour les PRAGMA
            conn.set_authorizer(None)
        else:
            connection = db.connection()
            # Sauvegarder l'authorizer existant et le retirer pour les PRAGMA
            connection.set_authorizer(None)
            conn = connection
            should_close = False

        try:
            cursor = conn.cursor()

            # 1. Colonnes via PRAGMA table_info
            cursor.execute(f"PRAGMA table_info({table_clean});")
            columns_raw = cursor.fetchall()
            if not columns_raw:
                raise ValueError(f"Table '{table_name}' introuvable en base.")

            columns = []
            for col in columns_raw:
                # col = (cid, name, type, notnull, dflt_value, pk)
                columns.append(
                    {
                        "name": col[1],
                        "type": col[2],
                        "not_null": bool(col[3]),
                        "default": col[4],
                        "primary_key": bool(col[5]),
                    }
                )

            # 2. Index via PRAGMA index_list
            cursor.execute(f"PRAGMA index_list({table_clean});")
            indexes_raw = cursor.fetchall()
            indexes = []
            for idx in indexes_raw:
                # idx = (seq, name, unique, origin, partial)
                idx_name = idx[1]
                # Récupérer les colonnes de l'index
                cursor.execute(f"PRAGMA index_info({idx_name});")
                idx_cols = [row[2] for row in cursor.fetchall()]  # row = (seqno, cid, name)
                indexes.append(
                    {
                        "name": idx_name,
                        "columns": idx_cols,
                        "unique": bool(idx[2]),
                    }
                )

            # 3. Foreign Keys via PRAGMA foreign_key_list
            cursor.execute(f"PRAGMA foreign_key_list({table_clean});")
            fks_raw = cursor.fetchall()
            foreign_keys = []
            for fk in fks_raw:
                # fk = (id, seq, table, from, to, on_update, on_delete, match)
                foreign_keys.append(
                    {
                        "from": fk[3],
                        "to_table": fk[2],
                        "to_column": fk[4],
                        "on_update": fk[5],
                        "on_delete": fk[6],
                    }
                )

            # 4. Contraintes (PK, UNIQUE, etc.) - déduites des index et PK
            constraints = []
            # Primary key
            pk_cols = [c["name"] for c in columns if c["primary_key"]]
            if pk_cols:
                constraints.append(
                    {
                        "name": f"{table_clean}_pkey",
                        "type": "PRIMARY KEY",
                        "columns": pk_cols,
                    }
                )
            # Unique indexes
            for idx in indexes:
                if idx["unique"]:
                    constraints.append(
                        {
                            "name": idx["name"],
                            "type": "UNIQUE",
                            "columns": idx["columns"],
                        }
                    )

            return {
                "table_name": table_clean,
                "columns": columns,
                "indexes": indexes,
                "foreign_keys": foreign_keys,
                "constraints": constraints,
            }
        except sqlite3.DatabaseError as e:
            raise ValueError(f"Erreur SQL lors de l'introspection : {e}") from e
        finally:
            if should_close:
                conn.close()
            else:
                conn.set_authorizer(None)
