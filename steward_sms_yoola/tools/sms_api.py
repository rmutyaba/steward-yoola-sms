# Part of Steward Yoola SMS. See LICENSE file for full copyright and licensing details.
import logging

import requests

from odoo.addons.sms.tools.sms_api import SmsApiBase

from .yoola import YoolaClient, YoolaError

_logger = logging.getLogger(__name__)

# YoolaError.kind -> state returned to sms.sms._send_with_api
KIND_TO_STATE = {
    "auth": "yoola_auth",
    "credit": "insufficient_credit",
    "number": "wrong_number_format",
    "server": "server_error",
}


class SmsApiYoola(SmsApiBase):
    PROVIDER_TO_SMS_FAILURE_TYPE = SmsApiBase.PROVIDER_TO_SMS_FAILURE_TYPE | {
        "insufficient_credit": "sms_credit",
        "yoola_auth": "sms_acc",
    }

    def _send_sms_batch(self, messages, delivery_reports_url=False):
        """Send through Yoola: one request per text, for all its numbers (see sms/tools/sms_api.py).

        Each result also carries ``yoola_message_id``, which ``sms.sms._handle_call_result_hook`` stores on the
        tracker so that delivery reports can find the SMS after it is deleted.
        """
        company = (self.company or self.env.company).sudo()
        client = YoolaClient(company.sms_yoola_api_key)
        results = []
        for message in messages:
            numbers = [
                dict(n, number=company._sms_yoola_e164(n["number"]))
                for n in message.get("numbers") or []
                if n.get("number")
            ]
            if not numbers:
                continue
            try:
                message_id, body = client.send(
                    [n["number"] for n in numbers],
                    message.get("content") or "",
                    sender=company.sms_yoola_sender or None,
                    sandbox=company.sms_yoola_sandbox,
                )
            except YoolaError as err:
                state = KIND_TO_STATE.get(err.kind, "server_error")
                results += [{"uuid": n["uuid"], "state": state, "failure_reason": str(err)} for n in numbers]
                if "balance" in err.body:
                    company._sms_yoola_set_balance(err.body["balance"])
                continue
            except requests.RequestException as err:
                _logger.warning("Yoola SMS: %s", err)
                results += [
                    {"uuid": n["uuid"], "state": "server_error", "failure_reason": f"Could not reach Yoola: {err}"}
                    for n in numbers
                ]
                continue
            if "balance" in body:
                company._sms_yoola_set_balance(body["balance"])
            for n in numbers:
                results.append(
                    {
                        "uuid": n["uuid"],
                        # Sandbox: Yoola accepts but sends nothing and never reports delivery.
                        "state": "delivered" if company.sms_yoola_sandbox else "success",
                        "yoola_message_id": message_id,
                        "yoola_number": n["number"],
                    }
                )
        return results

    def _get_sms_api_error_messages(self):
        errors = super()._get_sms_api_error_messages()
        errors.update(
            {
                "yoola_auth": self.env._("Yoola refused the API key. Check it in Settings > SMS (Yoola)."),
                "insufficient_credit": self.env._("Not enough Yoola SMS credit. Top up on the Yoola dashboard."),
                "wrong_number_format": self.env._("The number you're trying to reach is not correctly formatted."),
            }
        )
        return errors
