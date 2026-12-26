from dataclasses import asdict

from .tms import Unavailable


class Feed:
    def __init__(self, connect, gateway, tms):
        self.connect = connect
        self.gateway = gateway
        self.tms = tms

    def page(self, tenant):
        with self.connect() as db:
            db.execute("INSERT INTO feed_progress (tenant) VALUES (%s) ON CONFLICT DO NOTHING",
                       (tenant,))
            token = db.execute("SELECT next_page FROM feed_progress WHERE tenant=%s",
                               (tenant,)).fetchone()["next_page"]

        events, following = self.gateway.call(tenant, self.tms.page, tenant, token)
        if following is not None and following == token:
            raise Unavailable
        with self.connect() as db:
            # Commit the page and its checkpoint together. A concurrent reader
            # that finished first must not have its newer checkpoint overwritten.
            db.cursor().executemany(
                """INSERT INTO ndr_events (tenant, ndr_id, awb, reason, preferred, contact_ref, city, attempted_at, brand)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (tenant, ndr_id) DO NOTHING""",
                [(tenant, e.ndr_id, e.awb, e.reason, e.preferred or "en", e.contact_ref, e.city,
                  e.attempted_at, e.brand) for e in events],
            )
            db.execute("""UPDATE feed_progress SET next_page=%s
                          WHERE tenant=%s AND next_page IS NOT DISTINCT FROM %s""",
                       (following, tenant, token))
        return following

    def find(self, tenant, awb, key=None):
        if hasattr(self.tms, "lookup"):
            event = self.gateway.call(tenant, self.tms.lookup, tenant, awb, key)
            return asdict(event) if event else None
        # A credential is checked by the caller before reading this tenant's feed.
        # The seed data has one NDR per AWB. Don't guess if there are multiple.
        seen = set()
        while True:
            with self.connect() as db:
                rows = db.execute(
                    "SELECT ndr_id, reason, preferred, contact_ref, city, attempted_at, brand FROM ndr_events WHERE tenant=%s AND awb=%s LIMIT 2",
                    (tenant, awb),
                ).fetchall()
            if rows:
                return rows[0] if len(rows) == 1 else None
            if None in seen:
                return None
            following = self.page(tenant)
            if following in seen:
                raise Unavailable
            seen.add(following)
