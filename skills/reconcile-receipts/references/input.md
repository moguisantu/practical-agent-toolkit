# Normalized CSV contract

Use UTF-8 CSV, with headers and ordinary quoted fields (UTF-8 BOM supported). One row per transaction. PDF extraction, bank-specific layouts, OCR, payouts, FX pairing and line-level tax-law validation are outside the checker. Pagination hints are for the reviewer, not verified links. For reproducibility the fixtures are entirely synthetic.

| Field | Both receipts and posted statements |
|---|---|
| id | Unique, nonempty within this input, e.g. R12/S5. This is a row label; it is not the shared payment reference. |
| date | YYYY-MM-DD, local business date, not a timestamp. State which dates/zone you used if relevant. |
| merchant | Nonempty verified merchant or statement descriptor. No merchant aliases are guessed. |
| currency | Uppercase three-letter currency supplied by source, e.g. JPY, KWD; do not infer USD from "$". The script validates format, not legal tender. |
| amount | Signed final total: purchases positive, refunds negative on **both** inputs. Normalize the statement's sign if necessary. Plain decimal, no grouping, symbols or exponents; up to 15 whole digits and 6 decimals. No implicit rounding. |
| ref (optional) | Exact, case-sensitive merchant/order reference known to be the *same identifier namespace on both sources*. Otherwise blank. Do not use last four card digits or assume a bank transaction ID is an invoice ID. Conflicting nonblank refs rule out a match. |
| source (optional) | Local source locator such as receipt-04.pdf p2 or March card PDF p3 line 8. If blank the filename and ending CSV line number are recorded. Do not upload source documents by default. |

Extra receipt-only fields: `basis,subtotal,tax,tip,discount`. Put **nonnegative magnitudes** here, including for refunds. State `basis=net` for pretax subtotal or `gross` for a subtotal including tax but excluding the separately listed tip and discount. Gross does not add the tax field again. A discount already reflected in subtotal must not be subtracted again. When other adjustments (service fees, rounding, mixed gross/net) cannot be represented unambiguously, leave basis blank and report not checked.

* net expected = subtotal + tax + tip − discount
* gross expected = subtotal + tip − discount
* compare expected with abs(signed amount). Supply an explicit 0 **only when confirmed absent**. A missing required component or unknown basis means **not_checked**, even if total and card matches. No hidden tolerances.

**Pairing:** same currency, equal signed decimal amount and an inclusive ±N-day date window (0–31; default 3). Requires either the same normalized merchant (Unicode NFKC, case-fold, nonalphanumeric runs become spaces) or a shared nonblank reference; conflicting nonblank references veto a match. Multiple possible neighbors on either side produce ambiguity; no nearest-date, first-row or overwrite policy. Unmatched does not establish a loss. Same-day, same-normalized-merchant, same-signed-amount, same-currency groups are separate duplicate indicators. This cannot distinguish two people making identical purchases.

**Limits and outputs:** maximum 10,000 rows per side, 50,000 edges; dense candidates are rejected, never silently truncated. Use smaller periods with overlapping date windows and recheck boundary items before discarding possible pairs. Valid input with exceptions exits 0; malformed data exits 2 with an error on stderr. JSON is best for automation. The review CSV has a row per source record. All cells are quoted; formula-like free text (including full-width equivalents and obscured prefixes) gets a visible `TEXT: ` prefix, and nonprinting controls are displayed as Unicode escape sequences. Validated decimal amounts get no text prefix; spreadsheet interpretation still depends on import settings. JSON preserves parsed values (surrounding whitespace is normalized). Treat CSV as display-only, import text columns as text, and do not resave/reopen it as a source: no CSV escaping scheme guarantees safety for all spreadsheet programs. See [OWASP CSV Injection](https://owasp.org/www-community/attacks/CSV_Injection). Report files themselves are sensitive; keep them local unless the user specifies a recipient.

**Background:** [Expensify's troubleshooting notes](https://help.expensify.com/articles/new-expensify/reports-and-expenses/Why-Expenses-Duplicate) describe delayed posting, amount and currency differences in card/receipt duplicates. This independent offline reviewer does not import into or emulate that service.
