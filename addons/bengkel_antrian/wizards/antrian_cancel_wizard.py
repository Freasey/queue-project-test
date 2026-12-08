from odoo import fields, models


class AntrianCancelWizard(models.TransientModel):
    _name = "antrian.cancel.wizard"
    _description = "Batalkan Antrian"

    queue_ids = fields.Many2many("antrian.queue", string="Antrian", required=True)
    reason = fields.Selection(
        [
            ("pulang", "Customer pulang"),
            ("salah_input", "Salah input"),
            ("lainnya", "Lainnya"),
        ],
        string="Alasan",
        required=True,
        default="pulang",
    )
    note = fields.Char("Keterangan")

    def action_confirm(self):
        self.ensure_one()
        label = dict(self._fields["reason"].selection)[self.reason]
        reason = f"{label}: {self.note}" if self.note else label
        self.queue_ids.action_cancel_direct(reason)
        return {"type": "ir.actions.act_window_close"}
