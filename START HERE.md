# Owner Reports

Solnest AI  |  STR Tools  |  Member edition 1.0

These are working files. Keep the installed folder on a private local drive, outside a shared or synced folder. Do not send your configured folder to support. Keep passwords, tokens, signed URLs, property addresses and guest details out of chat. Use your accounts and the least access available for the task. Verify the account and property before reading live records. Check costs first. The classroom installer adds a release check to Claude Code. Keep the backup separate.

Open this folder in Claude Code. Ask it to read this guide and prepare a single test. Claude runs the commands. The account owner signs in or fills in blank settings locally. The commands below assume uv is installed. On a machine missing uv use the STR Tool Installer lesson first. Each Python environment belongs to its own tool. Use its .venv/bin/python on Mac or .venv/Scripts/python.exe on Windows wherever the instructions say PY. Use Git Bash for bash commands on Windows.

## Test the statement

Run `uv run --no-project --python 3.13 python setup_member.py`. Read owner-statements/SKILL.md. Work from this package root with PY set to the printed Python. Run `PY owner-statements/scripts/make_statement.py --sample`. Open the sample output. The fictional cabin has four reservations, $3,315 gross and $2,131.66 owed. The second file is an example long-term invoice. Keep your own company details in the settings described by the skill.

## Build a monthly owner package

1. Copy report.example.json into the sample output folder next to SampleLakesideCabin_March2026.pdf. Run `PY monthly.py "FULL PATH TO THE COPIED JSON"`. An eight-page example should appear with the real three-page sample PDF inserted before the closing page.
2. For live work, put one authorized property's reservations and receipts in a private month folder. Review the contract, commission base, tax treatment, cleaning fees and carryforward. Run make_statement.py with --input and --dry-run before building. Compare with the ledger and resolve any mismatch. The live build changes invoice counters and balances. Preserve a copy of the settings and earlier files before finalizing. Do not run a second live build to change the cover.
3. For the optional monthly report, copy the report example into a fresh private folder with the correct statement PDF. Replace every sample field. Use dollar-denominated amounts in one currency. Keep the same revenue basis across the property and market. The renderer derives occupancy, gross ADR, RevPAR and average stay. The channel counts must equal reservations, using up to four rows. Check month, name, booked nights, statement gross and owner payout manually against the source. A null owner_payout is for invoice-only reporting. Verify market and forward figures in your pricing tool and PMS. If evidence is missing or there are no stays, deliver the statement alone. Never retain sample values.
4. Set book_pdf and optional photo to files under that same folder. A blank photo gives a solid cover. Set company contact details. Keep text short. Run monthly.py on your JSON. It creates a separate file and refuses to replace it. Check every page for clipping, owner identity, numbers and the full embedded statement. For a revision, use a new JSON file name. Email stays in draft.

This edition includes the core report pages, not the separate internal maintenance and review inserts. No bookkeeping sync or automatic delivery is installed.
