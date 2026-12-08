import uuid
import pytz

from odoo import _, api, fields, models
from odoo.addons.base.models.res_partner import _tz_get
from odoo.exceptions import ValidationError


def _new_token():
    return uuid.uuid4().hex


class AntrianCabang(models.Model):
    _name = "antrian.cabang"
    _description = "Cabang Bengkel"
    _order = "sequence, id"

    name = fields.Char("Nama Cabang", required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    tz = fields.Selection(
        _tz_get, string="Zona Waktu", default="Asia/Jakarta", required=True
    )
    closing_time = fields.Float(
        "Jam Tutup Bengkel",
        default=17.0,
        help="Setelah jam ini, antrian yang dipanggil tetapi tidak hadir "
        "otomatis berstatus No Show.",
    )
    booking_tolerance_days = fields.Integer(
        "Toleransi Booking (hari)",
        default=1,
        help="1-7 = batas hari sebelum/sesudah tanggal booking yang masih dianggap "
        "Booking. 0 = tanpa batas. Dipakai saat integrasi IDMS Reservation aktif.",
    )
    max_recall = fields.Integer(
        "Maks. Panggil Ulang",
        default=3,
        help="Setelah dipanggil ulang sebanyak ini, antrian otomatis berstatus "
        "Tidak Hadir. Antrian Tidak Hadir masih bisa dipanggil lagi sampai jam tutup.",
    )
    monitor_token = fields.Char(
        "Token Monitor", default=lambda self: _new_token(), copy=False, readonly=True
    )
    monitor_url = fields.Char("URL Monitor TV", compute="_compute_monitor_url")
    service_advisor_ids = fields.One2many(
        "antrian.service.advisor", "cabang_id", string="Service Advisor"
    )
    service_advisor_count = fields.Integer(
        "Jumlah SA", compute="_compute_service_advisor_count"
    )

    _sql_constraints = [
        ("monitor_token_uniq", "unique(monitor_token)", "Token monitor harus unik."),
    ]

    @api.constrains("closing_time", "booking_tolerance_days", "max_recall")
    def _check_config(self):
        for cabang in self:
            if not 0 <= cabang.closing_time < 24:
                raise ValidationError(_("Jam tutup harus di antara 00:00 dan 23:59."))
            if not 0 <= cabang.booking_tolerance_days <= 7:
                raise ValidationError(_("Toleransi booking harus 0 sampai 7 hari."))
            if cabang.max_recall < 1:
                raise ValidationError(_("Maks. panggil ulang minimal 1."))

    def _compute_monitor_url(self):
        base_url = self.env["ir.config_parameter"].sudo().get_param("web.base.url")
        for cabang in self:
            cabang.monitor_url = (
                f"{base_url}/antrian/monitor/{cabang.monitor_token}"
                if cabang.monitor_token
                else False
            )

    @api.depends("service_advisor_ids")
    def _compute_service_advisor_count(self):
        for cabang in self:
            cabang.service_advisor_count = len(cabang.service_advisor_ids)

    def action_regenerate_monitor_token(self):
        """Ganti token jika URL monitor bocor. Monitor lama harus dibuka ulang."""
        for cabang in self:
            cabang.monitor_token = _new_token()

    def action_open_monitor(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_url",
            "url": f"/antrian/monitor/{self.monitor_token}",
            "target": "new",
        }

    # ------------------------------------------------------------------
    # Waktu lokal cabang
    # ------------------------------------------------------------------
    def _local_now(self):
        """Waktu sekarang di zona waktu cabang (naive datetime)."""
        self.ensure_one()
        tz = pytz.timezone(self.tz or "Asia/Jakarta")
        return pytz.utc.localize(fields.Datetime.now()).astimezone(tz).replace(tzinfo=None)

    def _local_today(self):
        return self._local_now().date()

    def _to_local(self, dt):
        """Ubah datetime UTC (naive, dari database) ke waktu lokal cabang."""
        self.ensure_one()
        if not dt:
            return False
        tz = pytz.timezone(self.tz or "Asia/Jakarta")
        return pytz.utc.localize(dt).astimezone(tz).replace(tzinfo=None)

    def _is_past_closing(self):
        self.ensure_one()
        now = self._local_now()
        return now.hour + now.minute / 60.0 >= self.closing_time

    @api.model
    def _get_default_cabang(self):
        return self.search([], limit=1)
