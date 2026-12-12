# Part of Steward Yoola SMS. See LICENSE file for full copyright and licensing details.
{
    "name": "Yoola SMS",
    "version": "19.0.1.0.0",
    "summary": "Send every SMS through Yoola SMS (Uganda), with delivery reports, credit balance and STOP replies",
    "description": """
Yoola SMS (yoolasms.com) as the SMS provider for every app that sends SMS: contacts, CRM, sales,
invoicing, events, marketing, and any module built on the standard SMS feature.

* Switch it on per company in Settings, with Yoola's API key and your approved sender ID
* Sandbox mode to check the set-up without sending or paying
* Delivery reports: Yoola's signed callbacks mark each SMS delivered or not delivered on the record's
  chatter; where callbacks cannot reach the server, reports are fetched every hour
* SMS credit balance, checked daily and after every send, with a notice to the administrators when low
* Replies to your Yoola number are logged on the contact; STOP opts the number out, START back in
* Numbers in local form (0772 123456) are sent in international form
""",
    "category": "Marketing/SMS",
    "author": "RBM Enterprise Solutions Ltd.",
    "website": "https://stewarderp.com",
    "license": "LGPL-3",
    "depends": ["sms"],
    "external_dependencies": {"python": ["requests"]},
    "data": [
        "data/cron_data.xml",
        "views/res_company_views.xml",
        "views/res_config_settings_views.xml",
        "views/sms_tracker_views.xml",
    ],
    "installable": True,
}
