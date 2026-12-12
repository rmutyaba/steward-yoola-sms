# Part of Steward Yoola SMS. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    sms_yoola_active = fields.Boolean(related="company_id.sms_yoola_active", readonly=False)
    sms_yoola_sandbox = fields.Boolean(related="company_id.sms_yoola_sandbox", readonly=False)
    sms_yoola_balance = fields.Float(related="company_id.sms_yoola_balance")

    def action_sms_yoola_account(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Yoola SMS Account"),
            "res_model": "res.company",
            "res_id": self.company_id.id,
            "view_mode": "form",
            "views": [(self.env.ref("steward_sms_yoola.res_company_view_form_sms_yoola").id, "form")],
            "target": "new",
        }
