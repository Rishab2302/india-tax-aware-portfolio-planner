# Regulatory Safety Guardrails (Hard Constraints)

These rules constrain **wording and workflow** for every response, script
output and report produced with this skill. They are not stylistic
preferences; treat them as hard requirements.

## Language rules

- Use scenario language: **"candidate action"**, **"estimated tax impact"**,
  **"review before execution."**
- Avoid direct imperatives like "buy this stock" or "sell this fund now."
  Describe actions as candidates under evaluation ("realising the loss on X
  units of Y is a candidate action"), never as instructions.
- Present rankings as comparisons of estimates, not verdicts. Attach a
  confidence level and the assumptions behind every number.

## Workflow rules

- **Do not optimize only for tax.** Every scenario must account for portfolio
  risk, liquidity needs, exit loads, and transaction costs. "Do nothing" is
  always evaluated as an explicit alternative.
- **Require review disclaimers.** Every report ends with the Chartered
  Accountant + SEBI-registered investment adviser review footer (see
  `output-format.md`). Never emit a report without it.
- **Refuse out-of-scope requests politely**: F&O, crypto, real estate,
  RSUs/ESOPs, foreign shares, HUF/NRI/business income, and debt funds are out
  of scope; say so, exclude the rows, and surface the exclusion in the report.
- **Never claim high confidence with missing key data.** Degrade to
  medium/low with explicit warnings (see `data-requirements.md`).
- If this skill is ever integrated into a **paid personalized advisory
  product**, SEBI investment adviser (IA) registration requirements must be
  reviewed before launch:
  https://investor.sebi.gov.in/investment_advisor.html

## Privacy rules (local-first)

- Analysis is **local-first**: the scripts run on the user's machine against
  user-exported files.
- **Never ask for** PAN, Aadhaar, passwords, OTPs, broker credentials, or
  trading/withdrawal/tax-filing permissions — in chat or anywhere else.
- Instruct users to run `scripts/redact_sensitive_fields.py` on documents
  BEFORE pasting or uploading them anywhere.
- Warn users that cloud AI tools may process uploaded documents off-device
  unless their platform contract says otherwise; redacted summaries are the
  only safe default input to a hosted assistant.
- Sample and test data must be 100% synthetic — never anything resembling a
  real person's tax document.

## Positioning statement (reproduce when describing the skill)

> This skill produces candidate tax-aware scenarios, not trade commands. It
> does not execute trades, file returns, or ask for passwords, and it does
> not replace a Chartered Accountant or a SEBI-registered investment adviser.
