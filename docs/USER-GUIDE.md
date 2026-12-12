# Yoola SMS for Odoo: User Guide

Send every SMS from your database through Yoola SMS, see whether each one was delivered, keep an eye on
your credit, and let people reply STOP.

## Before You Start

You need a Yoola SMS account (yoolasms.com) with SMS credit, its **API key** (dashboard › **My API Key**),
and a **sender ID** that Yoola has approved: the name people see as the sender, letters and digits only,
at most 11, such as RBMLTD.

## Switch It On

1. Open **Settings**, find **Send SMS** and tick **Send SMS through Yoola SMS**. Save.
2. Select **Configure Yoola Account**.

![Send SMS through Yoola SMS in Settings](images/settings.png)

## Set Up the Account

![The Yoola SMS account](images/account.png)

1. Enter the **Yoola API Key** and the **Sender ID**. Leave the sender ID empty to use Yoola's own name.
2. Leave **Yoola Sandbox** ticked while you check the set-up: Yoola accepts each message but sends nothing
   and charges nothing. Enter a **Test Number** and select **Send Test SMS**.
3. Untick **Yoola Sandbox** to send real SMS.
4. **Check Credit** shows how many SMS you can still send. When the credit falls below **Warn Below**, the
   administrators get a notice in their inbox. The credit is also read after every SMS and once a day.
5. **Delivery reports and replies**: copy the **Callback URL** into **My API Key** on the Yoola dashboard,
   and copy the callback secret shown there into **Callback Secret**. Your database must be on the internet
   with an https address. **Last Callback** shows when Yoola last got through. Until then, keep
   **Fetch Delivery Reports** ticked: the database asks Yoola every hour.

## Send SMS

Send SMS as you always do: the **SMS** button on a contact, an SMS template, an automated action, an SMS
marketing campaign. Numbers in local form (0772 123456) are sent in international form using the
company's country.

The envelope next to the message shows its state: sent to Yoola, then **delivered** once the network
confirms it, or an error with the reason (for example **Not Delivered: Absent subscriber**, or
**Insufficient Credit**). **Settings › Technical › Yoola SMS Delivery** lists every SMS with its result.

## Replies

If Yoola has given you a number people can reply to, replies appear on the contact's chatter. A reply of
**STOP** puts the number on the SMS blacklist; **START** takes it off. Replies from numbers that are not
in your contacts go to the administrators' inbox.

## What the System Will Not Let You Do

| You try to… | What happens |
|---|---|
| Enter a sender ID with spaces or more than 11 characters | Refused: letters and digits only, at most 11. |
| See the API key or callback secret without administrator rights | The fields are hidden. |
| Send a delivery report or reply without Yoola's signature | Refused, and nothing changes. |
| Send while Yoola refuses the key or has no credit | The SMS shows the error; fix it and use **Resend** on the envelope. |
