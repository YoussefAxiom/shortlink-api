"""All the database work for links and clicks."""

from __future__ import annotations

import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

CODE_ALPHABET = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
# No code this service mints or accepts is longer than 32 characters (custom codes
# are capped by the request model). Anything longer is not a link, and the path is
# never used to size a lookup or an error message.
MAX_CODE_LENGTH = 64
RESERVED_CODES = {
    "api", "docs", "redoc", "openapi.json", "health", "admin", "static", "favicon.ico",
}


class LinkNotFound(LookupError):
    pass


class LinkExpired(LookupError):
    pass


class CodeTaken(ValueError):
    pass


@dataclass
class Link:
    code: str
    target: str
    created_at: str
    expires_at: str | None
    owner_note: str | None
    id: int

    def as_dict(self, base_url: str) -> dict[str, Any]:
        return {
            "code": self.code,
            "short_url": f"{base_url}/{self.code}",
            "target": self.target,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "note": self.owner_note,
        }


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat().replace("+00:00", "Z")


class LinkStore:
    """Thin, explicit layer over SQLite. Every query is parameterised."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def generate_code(length: int = 7) -> str:
        return "".join(secrets.choice(CODE_ALPHABET) for _ in range(length))

    def _row_to_link(self, row: sqlite3.Row) -> Link:
        return Link(
            id=row["id"],
            code=row["code"],
            target=row["target"],
            created_at=row["created_at"],
            expires_at=row["expires_at"],
            owner_note=row["owner_note"],
        )

    # -- writes ------------------------------------------------------------
    def create(
        self,
        target: str,
        code: str | None = None,
        expires_in_days: int | None = None,
        note: str | None = None,
    ) -> Link:
        now = utcnow()
        expires_at = iso(now + timedelta(days=expires_in_days)) if expires_in_days else None

        attempts = 1 if code else 6
        chosen = code
        for _ in range(attempts):
            candidate = chosen or self.generate_code()
            try:
                cursor = self.conn.execute(
                    "INSERT INTO links (code, target, created_at, expires_at, owner_note)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (candidate, target, iso(now), expires_at, note),
                )
            except sqlite3.IntegrityError as exc:
                if code:
                    raise CodeTaken(f"code '{code}' is already used") from exc
                continue
            row = self.conn.execute("SELECT * FROM links WHERE id = ?", (cursor.lastrowid,)).fetchone()
            return self._row_to_link(row)
        raise CodeTaken("could not allocate a free code, try again")

    def delete(self, code: str) -> None:
        cursor = self.conn.execute("DELETE FROM links WHERE code = ?", (code,))
        if cursor.rowcount == 0:
            raise LinkNotFound(code)

    # -- reads -------------------------------------------------------------
    def get(self, code: str) -> Link:
        if len(code) > MAX_CODE_LENGTH:
            raise LinkNotFound(code[:MAX_CODE_LENGTH])
        row = self.conn.execute("SELECT * FROM links WHERE code = ?", (code,)).fetchone()
        if row is None:
            raise LinkNotFound(code)
        return self._row_to_link(row)

    def get_or_expire(self, code: str) -> Link:
        link = self.get(code)
        if link.expires_at:
            expires = datetime.fromisoformat(link.expires_at.replace("Z", "+00:00"))
            if expires <= utcnow():
                raise LinkExpired(code)
        return link

    def list_recent(self, limit: int = 20) -> list[Link]:
        """Newest first, expired links excluded: the list shows what still works."""
        rows = self.conn.execute(
            "SELECT * FROM links WHERE expires_at IS NULL OR expires_at > ?"
            " ORDER BY id DESC LIMIT ?",
            (iso(utcnow()), limit),
        ).fetchall()
        return [self._row_to_link(row) for row in rows]

    def count_links(self) -> int:
        """Exact count for /health: a LIMIT would quietly cap it."""
        return int(self.conn.execute("SELECT COUNT(*) AS n FROM links").fetchone()["n"])

    def purge(self, retention_days: int) -> dict[str, int]:
        """Retention: drop clicks and links older than the window.

        Links are deleted only when they are both expired and older than the
        window, so an active link never disappears because of age alone.
        """
        from datetime import timedelta

        cutoff = iso(utcnow() - timedelta(days=retention_days))
        clicks = self.conn.execute("DELETE FROM clicks WHERE clicked_at < ?", (cutoff,)).rowcount
        links = self.conn.execute(
            "DELETE FROM links WHERE created_at < ? AND expires_at IS NOT NULL AND expires_at < ?",
            (cutoff, iso(utcnow())),
        ).rowcount
        return {"clicks_deleted": clicks, "links_deleted": links}

    def code_exists(self, code: str) -> bool:
        return self.conn.execute("SELECT 1 FROM links WHERE code = ?", (code,)).fetchone() is not None

    # -- clicks ------------------------------------------------------------
    def record_click(self, link: Link, referrer: str | None, user_agent: str | None) -> None:
        self.conn.execute(
            "INSERT INTO clicks (link_id, clicked_at, referrer, user_agent) VALUES (?, ?, ?, ?)",
            (link.id, iso(utcnow()), (referrer or "")[:300], (user_agent or "")[:300]),
        )

    def stats(self, code: str) -> dict[str, Any]:
        link = self.get(code)
        total = self.conn.execute(
            "SELECT COUNT(*) AS n FROM clicks WHERE link_id = ?", (link.id,)
        ).fetchone()["n"]

        by_day = self.conn.execute(
            "SELECT substr(clicked_at, 1, 10) AS day, COUNT(*) AS n"
            " FROM clicks WHERE link_id = ? GROUP BY day ORDER BY day DESC LIMIT 14",
            (link.id,),
        ).fetchall()

        referrers = self.conn.execute(
            "SELECT COALESCE(NULLIF(referrer, ''), 'direct') AS source, COUNT(*) AS n"
            " FROM clicks WHERE link_id = ? GROUP BY source ORDER BY n DESC LIMIT 5",
            (link.id,),
        ).fetchall()

        return {
            "code": link.code,
            "target": link.target,
            "total_clicks": total,
            "clicks_by_day": [{"day": row["day"], "clicks": row["n"]} for row in by_day],
            "top_referrers": [{"source": row["source"], "clicks": row["n"]} for row in referrers],
        }
