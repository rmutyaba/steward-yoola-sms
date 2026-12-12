# Steward Yoola SMS

Yoola SMS (yoolasms.com) as the SMS provider for Odoo 19 Community and Enterprise, built by RBM Enterprise
Solutions Ltd. It is sold on its own as **Yoola SMS for Odoo** and is also the SMS engine of Steward ERP.

## Module

`steward_sms_yoola` (depends only on the standard `sms` module). Switch it on per company and every SMS
the database sends through the standard SMS feature goes through Yoola: contacts, CRM, sales, invoicing,
events, marketing, and any module built on it. Companies that leave it off keep their current provider.

| Feature | How |
|---|---|
| Sending | One JSON request per text to `https://yoolasms.com/api/v1/send` for all its numbers (`api_key`, `message`, `phone` as comma-separated international digits, `sender`, `sandbox`). Local numbers (0772 123456) are put in international form from the company's country. |
| Sandbox | Yoola checks the request, sends nothing and charges nothing. Sandbox SMS show as sent. |
| Errors | Rejected key, no credit, bad number and network failures show on the message's SMS envelope with Odoo's own failure types (Unregistered Account, Insufficient Credit, Wrong Number Format, Server Error). |
| Delivery reports | Yoola's signed callback (HMAC-SHA256 of the raw body with the callback secret, `X-YoolaSMS-Signature`) at `/sms_yoola/callback/<company id>` turns the envelope green (delivered) or red (Not Delivered / Rejected, with the network's reason). Where callbacks cannot reach the server, a cron asks `delivery_report` every hour for SMS of the last 3 days. Retries of the same callback are harmless. |
| Credit | Read after every send, daily, and with **Check Credit**. Below **Warn Below**, the administrators get one inbox notice until it is topped up. |
| Replies | `inbound_sms` callbacks are logged on the contact with that number. STOP (and UNSUBSCRIBE, CANCEL, END, QUIT) adds the number to the phone blacklist; START removes it. Replies from unknown numbers go to the administrators' inbox. |
| Delivery log | Settings › Technical › Yoola SMS Delivery lists each SMS with its Yoola id and result. |

Extension points for other modules (Steward ERP's messaging bridge uses them): `res.company._sms_yoola_client()`,
`_sms_yoola_on_delivery()`, `_sms_yoola_pending_message_ids()`, `_sms_yoola_on_inbound()`.
The pure-Python client is `steward_sms_yoola/tools/yoola.py`.

User guide: [docs/USER-GUIDE.md](docs/USER-GUIDE.md).

## Licences

- This repository: **LGPL-3** ([LICENSE](LICENSE)). Steward ERP uses it under this licence.
- The copy RBM sells: **OPL-1** ([SALE-LICENSE.txt](SALE-LICENSE.txt)). Build it with
  `python tools/build_sale_package.py --price <price> --currency EUR`, which writes
  `dist/steward_sms_yoola-<version>-OPL-1.zip` (manifest licence and price set, OPL-1 headers and LICENSE, no tests).

## Tests

Every Yoola call is mocked; nothing is sent. 18 tests: the client, sending from any record, batching,
sandbox, each error, other companies unaffected, settings and secret fields, credit warnings, delivery
callbacks (signed, unsigned, retried), the hourly report cron, and STOP / START replies.

```bash
odoo-bin --addons-path=<odoo>/addons,. -d test -i steward_sms_yoola --test-tags=/steward_sms_yoola --stop-after-init
```

## Still to confirm with a live Yoola account

Yoola publishes response samples only for a successful send. The readers for errors, `balance` and
`delivery_report` accept the usual shapes and keep Yoola's own text when they cannot parse it; check them on
the first live test.
