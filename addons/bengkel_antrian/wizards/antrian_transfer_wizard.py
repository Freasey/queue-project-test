from odoo import fields, models


class AntrianTransferWizard(models.TransientModel):
    _name = "antrian.transfer.wizard"
    _description = "Transfer Antrian ke SA Lain"

    queue_id = fields.Many2one("antrian.queue", string="Antrian", required=True)
    current_sa_id = fields.Many2one(related="queue_id.sa_id", string="SA Sekarang")
    cabang_id = fields.Many2one(related="queue_id.cabang_id")
    new_sa_id = fields.Many2one(
        "antrian.service.advisor",
        string="SA Tujuan",
        required=True,
        domain="[('cabang_id', '=', cabang_id), ('id', '!=', current_sa_id)]",
    )

    def action_transfer(self):
        self.ensure_one()
        self.queue_id._transfer_to(self.new_sa_id)
        return {"type": "ir.actions.act_window_close"}
