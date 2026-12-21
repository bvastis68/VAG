---
name: vag-one-pager
description: Build a one-page client PDF in the Vastis Advisory Group house format (navy, gold, cream, Playfair Display and DM Sans). One headline number, where the client is today, three recommendations, an optional allocation shift, the tax impact, and next steps with owners. Use when Bill or the team asks for a "one-pager", "client one-pager", "one-page summary", "leave-behind", "meeting summary PDF", or a single page explaining a recommendation such as moving off the 60/40, adding alternatives, raising cash, an estate or Holdco move, or a tax-loss harvest. For the full five-page cash-need or year-end report, use vag-tax-aware-plan instead.
---

# VAG One-Pager

One Letter-size PDF a client reads in two minutes. The layout, fonts and disclaimer are fixed in `scripts/build_one_pager.js`. Your job is the numbers and the words.

Defer to `firm-context` for account taxonomy, house views and style. Use `financial-plan-ca` rules for any residency or cross-border point.

## Inputs to gather first

1. **Who and why.** Client household name as it should print, and the one decision this page supports.
2. **The facts.** Holdings, account types, book values and the figures behind every number on the page. Take these from the client's latest Wealth Review, the portfolio platform, or what Bill supplies.
3. **Status.** Residency, U.S. person status and eligible-investor status if alternatives are on the page.

Ask Bill only for what is missing and essential. Never invent a holding, balance, return or tax figure. If a number is not sourced, it does not go on the page.

## Workflow

1. **Pick the headline number.** The single dollar benefit or outcome the client should remember. Phrase it "About $X". Never round up to flatter.
2. **Write the spec.** Copy `examples/sample_one_pager.json` and replace every field. Keep the structure.
3. **Build.** From the repository root:
   ```bash
   node .claude/skills/vag-one-pager/scripts/build_one_pager.js spec.json "[Client]_One_Pager_[YYYY-MM].pdf"
   ```
   If `puppeteer` is missing, run `npm install` at the repository root first. Where a Chrome or Chromium binary already exists, use `PUPPETEER_SKIP_DOWNLOAD=1 npm install`. Set `CHROME_PATH` if the script cannot find the browser.
4. **Fix what the script reports.** `ERROR` lines block the build: wrong item counts, allocation not summing to 100%, text over its limit, or content running past one page. When it runs past one page the script deletes the PDF. Shorten text, do not drop sections. `WARN` lines flag house-style breaks (em dashes, semicolons, "guarantee"). Fix them.
5. **Look at it.** Render the page to an image (`pdftoppm -png -r 80 file.pdf out`) and check it before sending anything on.
6. **Deliver.** Share the PDF, then list in chat every figure that needs confirming and who confirms it.

## Spec fields and limits

| Field | Rule |
|---|---|
| `client.name` | Required. Prints in the header. |
| `date` | Required, e.g. "December 2026". |
| `title` | Required, 70 characters max. Lead with the answer, not the topic. |
| `subtitle` | Optional, 140 max. |
| `stat.value` / `stat.label` | Required. Value 20 max ("About $41,000"), label 80 max. |
| `situation` | 2 to 3 bullets, 160 characters each. Facts, not advice. |
| `recommendations` | Exactly 3. `headline` plus optional `detail` (200 max). |
| `allocation` | Optional. 2 to 6 `rows` of `label`, `current`, `proposed` in %. Each column sums to 100. Optional `heading`, `note`. |
| `tax_impact` | 2 to 4 rows of `label` and `value`. Label 60 max. |
| `tax_heading` | Optional. Defaults to "Tax impact (estimates)". |
| `next_steps` | 2 to 4 rows of `action` (110 max), `owner`, optional `due`. Owners are Billy, Sydney or Jason unless Bill names someone else. |
| `advisor` | Optional. Overrides name, title or firm, and adds `phone` or `email`. Print contact details only when Bill supplies them. |

## Writing rules

- Short sentences. Active voice. Plain words a client uses. No jargon on this page.
- No em dashes, no semicolons, no emojis.
- Every figure is an estimate. Say "About". Flag anything stale or unconfirmed in chat, not on the page.
- Alternatives on the page: state that they are less liquid and report quarterly with a lag. The sample's allocation note does this.
- Do not add "subject to compliance review" to the page. The disclaimer prints automatically.
- Run `plain-writing` over the text if it reads stiff.

## Disclaimer and compliance

The footer prints `references/disclaimer.md`. It is a **draft** until RBC DS compliance approves it. While its `STATUS: DRAFT` line is present, every PDF carries a red "Draft disclaimer, not for client distribution" stamp. To release the template, paste the approved text into that file and delete the `STATUS` line. Do not remove the stamp any other way.

Every one-pager is staged for Bill's sign-off before it goes to a client.

## Files

- `scripts/build_one_pager.js`: validates the spec and renders the PDF. Fails on more than one page.
- `references/disclaimer.md`: footer text and draft status.
- `examples/sample_one_pager.json`: a fictional household. Use it for structure only, never its numbers.
- `examples/sample_one_pager.pdf`: the reference render of that spec.
- `assets/fonts/`: Playfair Display and DM Sans, SIL Open Font License (licence files alongside).
