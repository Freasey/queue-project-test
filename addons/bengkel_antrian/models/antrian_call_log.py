from odoo import fields, models


class AntrianCallLog(models.Model):
    """Riwayat panggilan suara. Monitor TV membaca log baru lalu memutarnya berurutan."""

    _name = "antrian.call.log"
    _description = "Log Panggilan Antrian"
    _order = "id desc"

    queue_id = fields.Many2one(
        "antrian.queue", string="Antrian", required=True, ondelete="cascade", index=True
    )
    cabang_id = fields.Many2one(
        related="queue_id.cabang_id", store=True, index=True, string="Cabang"
    )
    kind = fields.Selection(
        [
            ("call", "Panggil"),
            ("recall", "Panggil Ulang"),
            ("transfer", "Transfer SA"),
            ("cashier", "Counter Call (Kasir)"),
        ],
        string="Jenis",
        required=True,
    )
    destination = fields.Char("Tujuan", help="Meja SA atau Kasir")
    message = fields.Char("Teks Suara", required=True)
    user_id = fields.Many2one(
        "res.users", string="Oleh", default=lambda self: self.env.user
    )
