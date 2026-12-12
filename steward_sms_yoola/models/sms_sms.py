# Part of Steward Yoola SMS. See LICENSE file for full copyright and licensing details.
from collections import defaultdict

from odoo import models

from ..tools.sms_api import SmsApiYoola


class SmsSms(models.Model):
    _inherit = "sms.sms"

    def _split_by_api(self):
        """Companies that send through Yoola get their own API object; the rest go on as before."""
        by_company = defaultdict(lambda: self.env["sms.sms"])
        for sms in self:
            by_company[sms._get_sms_company()] += sms
        others = self.browse()
        for company, company_sms in by_company.items():
            if company.sms_yoola_active:
                api = SmsApiYoola(self.env)
                api._set_company(company)
                yield api, company_sms
            else:
                others += company_sms
        if others:
            yield from super(SmsSms, others)._split_by_api()

    def _get_send_batch_size(self):
        if any(company.sms_yoola_active for company in self._get_sms_company()):
            return int(self.env["ir.config_parameter"].sudo().get_param("steward_sms_yoola.batch_size", 100))
        return super()._get_send_batch_size()

    def _handle_call_result_hook(self, results):
        """Keep Yoola's message id on the tracker: the SMS itself is deleted once sent."""
        by_uuid = self.grouped("uuid")
        for result in results:
            sms = by_uuid.get(result.get("uuid"))
            if sms and sms.sms_tracker_id and result.get("yoola_message_id"):
                sms.sms_tracker_id.sudo().write(
                    {
                        "sms_yoola_message_id": result["yoola_message_id"],
                        "sms_yoola_number": result.get("yoola_number") or sms.number,
                        "sms_yoola_company_id": sms._get_sms_company().id,
                    }
                )
        return super()._handle_call_result_hook(results)

    def _send(self, unlink_failed=False, unlink_sent=True, raise_exception=False):
        if not self.env.context.get("sms_api") and self:
            company = self._get_sms_company()
            if len(company) == 1 and company.sms_yoola_active:
                api = SmsApiYoola(self.env)
                api._set_company(company)
                self = self.with_context(sms_api=api)
        return super()._send(unlink_failed=unlink_failed, unlink_sent=unlink_sent, raise_exception=raise_exception)
