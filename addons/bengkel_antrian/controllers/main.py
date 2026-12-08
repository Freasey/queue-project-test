from werkzeug.exceptions import NotFound

from odoo import http
from odoo.http import request


class AntrianController(http.Controller):
    def _cabang_by_token(self, token):
        cabang = (
            request.env["antrian.cabang"].sudo().search([("monitor_token", "=", token)], limit=1)
            if token
            else None
        )
        if not cabang:
            raise NotFound()
        return cabang

    @http.route("/antrian/monitor/<string:token>", type="http", auth="public", sitemap=False)
    def monitor(self, token, **kw):
        """Halaman monitor TV (tanpa login, dilindungi token di URL)."""
        cabang = self._cabang_by_token(token)
        return request.render(
            "bengkel_antrian.monitor_page", {"cabang": cabang, "token": token}
        )

    @http.route(
        "/antrian/monitor/<string:token>/data",
        type="http",
        auth="public",
        methods=["GET"],
        sitemap=False,
    )
    def monitor_data(self, token, after=None, **kw):
        cabang = self._cabang_by_token(token)
        try:
            after = max(int(after), 0) if after is not None else None
        except (TypeError, ValueError):
            after = None
        data = request.env["antrian.queue"].sudo()._monitor_data(cabang, after)
        response = request.make_json_response(data)
        response.headers["Cache-Control"] = "no-store"
        return response

    @http.route("/antrian/gatepass/<string:token>", type="http", auth="public", sitemap=False)
    def gate_pass(self, token, **kw):
        """Gate pass QR: dicetak kasir atau ditampilkan di HP customer."""
        ticket = (
            request.env["antrian.queue"].sudo().search([("gate_pass_token", "=", token)], limit=1)
            if token
            else None
        )
        if not ticket:
            raise NotFound()
        return request.render(
            "bengkel_antrian.gate_pass_page",
            {
                "ticket": ticket,
                "paid_time": ticket._fmt_time(ticket.paid_time),
                "gate_out_time": ticket._fmt_time(ticket.gate_out_time),
                "qr_url": "/report/barcode/?barcode_type=QR&value=%s&width=320&height=320" % token,
            },
        )
