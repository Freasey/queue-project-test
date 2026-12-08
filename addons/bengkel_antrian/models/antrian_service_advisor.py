from odoo import fields, models


class AntrianServiceAdvisor(models.Model):
    _name = "antrian.service.advisor"
    _description = "Service Advisor"
    _order = "cabang_id, meja, id"

    user_id = fields.Many2one(
        "res.users", string="User Login", required=True, ondelete="restrict"
    )
    name = fields.Char(related="user_id.name", store=True, string="Nama SA")
    cabang_id = fields.Many2one(
        "antrian.cabang",
        string="Cabang",
        required=True,
        default=lambda self: self.env["antrian.cabang"]._get_default_cabang(),
    )
    meja = fields.Char(
        "Meja / Counter",
        required=True,
        help='Disebut dalam suara panggilan, mis. "Meja 2".',
    )
    booking_only = fields.Boolean(
        "Khusus Booking", help="SA ini hanya bisa memanggil antrian Booking."
    )
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ("user_uniq", "unique(user_id)", "Satu user hanya boleh terdaftar sebagai satu SA."),
    ]

    def _compute_display_name(self):
        for sa in self:
            sa.display_name = f"{sa.name or ''} ({sa.meja})" if sa.meja else sa.name
