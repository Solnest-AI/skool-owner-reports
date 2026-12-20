---
name: owner-statements
description: >
  Builds a finished, print-ready monthly owner statement PDF for each short-term rental a
  property manager runs: a summary page, a reservation detail page and an invoice, in the
  manager's own company name and logo. Also builds a one-page management fee invoice for a
  long-term rental, and drafts the email that sends each statement to its owner. Use it
  whenever the user asks to make, build, run, redo or send owner statements, owner reports,
  the monthly owner run, a property statement or a management fee invoice, names a month
  they want statements for ("let's do the March statements"), pastes a month of bookings
  and expenses for a property, or says "show me the sample statement".
---

# Owner Statements

Turns one month of bookings and expenses into a finished owner statement PDF per property:

- **Page 1, Summary:** property, owner, the balance due to the owner, and the revenue summary from gross bookings down to net income.
- **Page 2, Reservation detail:** every stay with gross, cleaning, net revenue, commission and net to owner, plus occupancy, average daily rate and RevPAR. Busy months flow onto extra pages by themselves.
- **Page 3, Invoice:** the management fee, each billable expense in full, any flat monthly fee, tax on the fees, total.

For a long-term rental it builds a one-page management fee invoice instead.

Everything on the page that names the manager (company name, address, tax number, contact line, logo) comes from the user's own settings. Nothing is built in.

## Skool member setup

Use START HERE.md in this extracted package. Work in the member’s private folder and use their own accounts. Keep keys out of chat. Use the registered classroom updater. Preserve unrelated settings and other installations.


## The commands

Every command runs through the skill's own Python. Run them yourself; the user never types one.

```bash
SK=owner-statements/scripts
"$PY" "$SK/settings.py"                                  # show settings, owner list, folders (read-only)
"$PY" "$SK/make_statement.py" --sample                   # build the made-up sample property
"$PY" "$SK/make_statement.py" --input <file> --dry-run   # show every number, write nothing
"$PY" "$SK/make_statement.py" --input <file>             # build the PDFs
```

## Step 0: Settings (first run only)

Run `settings.py`. If it shows `"first_run": true`, ask these in one message, then save the answers:

1. "What company name goes on the statements? And the address, email and phone you want printed?"
2. "Do you charge tax on your management fees (GST, HST, VAT, sales tax)? What is it called, what rate, and what is your tax number? Say no if you don't."
3. "What is your usual management fee, as a percent of rental revenue after cleaning? Any flat monthly fee per property?"
4. "When a booking's guest taxes land in your payout, do you keep and remit them yourself, or pay them to the owner to remit? If you are not sure, ask your accountant; I'll set it to 'you remit' for now."
5. "Do you have a logo file? Tell me where it is, or skip it and the company name prints instead."

```bash
"$PY" "$SK/settings.py" --save '{"company": {"name": "<name>", "address": "<one line>", "email": "<email>", "phone": "<phone>", "tax_number_label": "GST No.", "tax_number": "<number>"}, "currency_prefix": "", "fee_tax_name": "GST", "fee_tax_rate": 0.05, "default_mgmt_rate": 0.2, "monthly_fee": 0, "guest_tax_treatment": "withheld"}'
"$PY" "$SK/settings.py" --logo "<path to their logo.png or .jpg>"
```

That line is only the shape. Use their real answers, never these sample values. Rates are shares: 20 percent is `0.2`. No tax on fees is `"fee_tax_rate": 0`, and then no tax row prints at all. `currency_prefix` is the letters before the dollar sign (`"CA"` prints CA$1,234.00); leave it empty for plain $.

Then add each property (ask for the list: property name, owner name, owner mailing address, owner email, and the rate if it differs from the usual):

```bash
"$PY" "$SK/settings.py" --save-property '{"name": "<property>", "kind": "str", "location": "<town>", "owner_name": "<owner>", "owner_address": "<line 1>\n<line 2>", "owner_email": "<email>", "mgmt_rate": 0.2}'
```

`kind` is `"str"` for a short-term rental or `"ltr"` for a long-term one. A long-term rental also takes `"address"`, `"tenant_name"` and `"monthly_rent"`. `mgmt_rate` and `monthly_fee` on a property win over the usual ones (a `monthly_fee` of `0` means that property is not charged the flat fee, and no line prints). Read the saved settings back to the user in a few lines.

## Step 1: Collect the month

Ask which month. If today is after the 10th, offer last month.

For each short-term rental you need:

- **Every reservation that checked in that month:** dates, nights, platform, confirmation code, the booking total, and the cleaning fee inside it.
- **Guest taxes, split two ways:** tax the platform collected and remitted itself (`platform_tax`, shown in a note only), and tax that landed in the manager's payout (`guest_tax`, which the manager now holds). Neither is part of `gross`.
- **Billable expenses:** what the owner is being charged back, each with its full description and amount.

Where the numbers come from, in this order:

1. If the user pastes or attaches them (a bookkeeper's summary, a platform export, a spreadsheet), use those.
2. If a booking tool is connected in this Claude Code (a property management system, a channel manager), read the month's reservations from it and show the user what you pulled.
3. Otherwise ask the user for them.

Rules that are not optional:

- **Never invent, estimate or round a number.** If a figure is missing, ask. If totals do not add up to what the user expected, stop and show the difference before building anything.
- **Cleaning is a pass-through.** The guest pays it, the cleaner gets it. It is taken off before the management fee is worked out, and it is never called an owner expense in any note or email.
- **The management fee is never charged on guest taxes.**
- **Billable expenses are real costs charged back to the owner** (laundry, supplies restock, a one-off purchase). Use the description as it reads on the receipt, in full.

## Step 2: Write the month's input file

Save one file for the month at `~/.solnest/owner-statements/statements/<YYYY-MM>/input.json`: a list with one object per property.

```json
[
  {
    "property": "<name exactly as in the owner list>",
    "month": "2026-03",
    "reservations": [
      {"dates": "Mar 6 - 8", "nights": 2, "platform": "Airbnb", "code": "<confirmation code>",
       "gross": 640.00, "cleaning": 120.00, "guest_tax": 0, "platform_tax": 0}
    ],
    "expenses": [
      {"description": "<full description>", "amount": 24.99}
    ]
  },
  {
    "property": "<a long-term rental from the owner list>",
    "month": "2026-03",
    "extras": [{"description": "Internet", "amount": 60.00}]
  }
]
```

- `gross` is what the booking paid in total, not counting guest taxes.
- A long-term rental takes its rent and tenant from the owner list. Put `"monthly_rent"` in the input only when this month differs (a part month, for example). `extras` are other amounts collected with the rent and passed through in full; the fee is worked out on base rent only.
- A property with no bookings and no expenses that month is left out. Tell the user which ones you left out and why.

The math the script does (you never do it by hand):

```
net commissionable = gross - cleaning
management fee     = net commissionable x rate
tax on fees        = (management fee + flat monthly fee) x fee tax rate
net revenue        = net commissionable - management fee - flat monthly fee - tax on fees
net income         = net revenue - billable expenses
balance to owner   = net income                  (guest tax kept and remitted by the manager)
                   = net income + guest tax      (guest tax paid to the owner)
```

## Step 3: Dry run, then a plain yes

```bash
"$PY" "$SK/make_statement.py" --input ~/.solnest/owner-statements/statements/<YYYY-MM>/input.json --dry-run
```

It works everything out and writes nothing. Show the user one line per property: stays, gross, management fee, expenses, guest tax held, balance to owner, and the invoice number it will use. Then ask: "Build these?" A plain yes is enough. If it prints `STOP:`, read the reason, fix the input or the owner list, and run it again.

## Step 4: Build

Same command without `--dry-run`. Add `--invoice-date "April 9, 2026"` if the user wants a date other than today on the invoice.

- PDFs are saved to `Documents/Owner Statements/<YYYY-MM>/` (or the user's `output_dir`), one per property: `<Property>_<MonthYear>.pdf`, and `<Property>_LTR_<MonthYear>.pdf` for a long-term rental.
- The data behind each PDF is saved beside the input, so a statement can always be rebuilt exactly.
- **Invoice numbers** come from `invoice_counter.json`. A property and month that already has a number keeps it, so building a month again never burns a number. Never pick a number by hand. The first invoice ever starts at `next_invoice_no` in the settings; ask the user once if they already have a numbering to continue from.
- **A month that nets below zero is not billed.** The statement shows a balance of 0.00 and a line carrying the shortfall to next month, and the script saves it in `carryforwards.json`. Next month's statement takes it off by itself. Tell the user when this happens, and suggest holding that owner's email until they have looked at it.

## Step 5: Check every PDF

Open each PDF and look at every page before you tell the user it is done:

- The owner's real name is on page 1 (never the words "Property Owner").
- Balance Due to Owner on page 1 matches the dry run.
- The reservation count on page 2 matches the input, and no text runs over another line or off the page.
- The invoice lists every expense in full.

If something is wrong, fix the input and build again. The invoice number stays the same.

## Step 6: Draft the owner emails (drafts only)

If an email tool is connected in this Claude Code, offer to draft one email per owner with their PDF attached. Skip any property the user owns themselves, and any owner with no email saved (say which). **Create drafts only. Never send.** The user reads and sends them.

Subject: `<Property> - <Month Year> Owner Statement`

```
Hi <owner first name>,

Please find attached your <Month Year> owner statement for <Property>.

<One or two sentences on the month from the real numbers: stays, occupancy, the balance.
Vary it per property so they do not all read the same. Never call cleaning an expense.>

<Guest tax line, only when the manager keeps and remits guest tax: "The guest-stay taxes
collected on your bookings are held and remitted by us on your behalf. The amount for this
month is shown in the note on your statement.">

If you have any questions or would like to walk through it together, just reply to this email.

<the user's name>
<company name>
```

If no email tool is connected, say so in one line and give the user the folder with the PDFs.

## Step 7: Tell the user what happened

One short message: each PDF with its path and page count, each balance to owner, any shortfall carried forward, any guest tax held (the total the manager now owes the tax office), which email drafts were made, and anything you could not do.

If a cloud drive tool is connected and the user wants the statements filed there, ask where once, save the answer in `my-instructions.md`, and file one copy of each PDF. When replacing a statement that was already filed, remove the old copy so two versions never sit side by side.

## Fixing a month that was already sent

Change the saved input for that month and build it again. The property keeps its invoice number. Tell the user plainly that the numbers changed from what the owner received, and by how much, before anything is re-sent.

## The sample

"Show me the sample statement" runs `make_statement.py --sample`. It builds a made-up property (Sample Lakeside Cabin) and a made-up long-term rental into `Documents/Owner Statements/Sample/`, using the user's company details if they are saved. It uses no real invoice number and changes nothing of the user's.

## Settings reference

`settings.py --save '{...}'` saves only what you pass and keeps the rest.

| Setting | What it is |
|---|---|
| `company` | `name`, `address`, `email`, `phone`, `website`, `tax_number_label`, `tax_number` |
| `currency_prefix` | Letters before the dollar sign. `"CA"` prints CA$1,234.00 |
| `fee_tax_name`, `fee_tax_rate` | Tax on the manager's own fees. Rate 0 means none |
| `default_mgmt_rate` | Usual management fee as a share (0.2 is 20 percent) |
| `monthly_fee`, `monthly_fee_label` | A flat monthly fee per property, and what to call it |
| `guest_tax_treatment` | `"withheld"` (manager remits) or `"paid_to_owner"` |
| `ltr_mgmt_rate` | Long-term rental fee as a share of base rent |
| `output_dir` | Where PDFs are saved. Empty means Documents/Owner Statements |
| `next_invoice_no` | Where numbering starts, for the very first invoice only |
| `colors` | Optional: `paper`, `ink`, `accent`, `accent_deep`, `muted`, `faint`, `highlight` as `#RRGGBB` |

Owner list: `settings.py --save-property '{...}'` adds or changes one property, `--remove-property "<name>"` takes one off. Logo: `settings.py --logo <file>`.

## Design rules (do not change them in the scripts)

- Warm paper background, hairline rules, no filled table headers, no rounded cards.
- One dark filled block per page (the balance, or the total due) and one highlighted figure.
- Money is right-aligned. Deductions print in parentheses.
- The fonts (Cormorant Garamond, Inter Tight) ship with the skill under the SIL Open Font License, so the PDF looks the same on every computer.
- A user who wants their own colours sets `colors` in the settings. The layout itself is fixed.

## What this tool does not do

- It does not move money, pay an owner or file a tax return. It makes the documents.
- It does not send email. It drafts.
- It is not tax advice. Which guest taxes apply, and who remits them, is a question for the user's accountant.
