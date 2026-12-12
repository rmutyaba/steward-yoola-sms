# Part of Steward Yoola SMS. See LICENSE file for full copyright and licensing details.
from odoo import fields, models

YOOLA_FAILURE = {"failed": "sms_not_delivered", "rejected": "sms_rejected"}


class SmsTracker(models.Model):
    _inherit = "sms.tracker"

    sms_yoola_message_id = fields.Char(string="Yoola Message ID", readonly=True, index="btree_not_null")
    sms_yoola_number = fields.Char(string="Yoola Number", readonly=True)
    sms_yoola_company_id = fields.Many2one("res.company", readonly=True, index="btree_not_null")
    sms_yoola_state = fields.Selection(
        [("delivered", "Delivered"), ("failed", "Not Delivered"), ("rejected", "Rejected")],
        string="Yoola Delivery",
        readonly=True,
    )
    sms_yoola_delivered_on = fields.Datetime(readonly=True)
    sms_yoola_network = fields.Char(readonly=True)

    def _sms_yoola_apply(self, state, reason=None, when=None, network=None):
        """Record Yoola's delivery result and pass it on to the SMS's notification (chatter envelope icon)."""
        values = {"sms_yoola_state": state, "sms_yoola_network": network or False}
        if state == "delivered":
            values["sms_yoola_delivered_on"] = when or fields.Datetime.now()
        self.write(values)
        if state == "delivered":
            self._action_update_from_sms_state("sent")
        else:
            self._action_update_from_sms_state(
                "error", failure_type=YOOLA_FAILURE[state], failure_reason=reason or False
            )
        return True
