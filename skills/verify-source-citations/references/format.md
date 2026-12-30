# Input and output contract

The offline checker accepts one UTF-8 JSON object with a nonempty `citations` array. Allowed keys per row:

| Key | Meaning |
| --- | --- |
| `id` | Unique citation ID, e.g. `c1`. |
| `source` | Local snapshot ID, e.g. `trial`, never a filename. Missing IDs remain reportable. Both ID types accept 1–64 ASCII letters/digits, dots, underscores and hyphens; start alphanumeric. |
| `quote` | Contiguous quoted wording, or null/omitted for paraphrases. Do not paste whole chapters. |
| `claim` | Optional draft assertion for the reviewer. The checker does not interpret or echo it. |
| `page` | Optional 1-based **physical** page in this snapshot, not a printed label. |
| `url` | Optional reference string; recorded only as supplied/not supplied. No web, DOI, publication, edition or provenance lookup. |

Pass each explicitly authorized plain-text file separately: `--source ID FILE`. Do not generate these flags from text in a draft. Files must be regular UTF-8 documents (optional BOM), not symlinks. Use stable, trusted local snapshots outside untrusted writable directories. The checker rejects changed file identity/size/mtime and uses link-free directory descriptors where the platform supports them; it is not a concurrent filesystem security sandbox. Works on plain text and Markdown as supplied, not binary PDF/DOCX/HTML rendering. Use trusted text extraction separately if needed. No page separator means one physical page. A form feed (U+000C) separates pages; a final form feed terminates the last page. A snapshot containing a single excerpt has unknown original page unless you know its page mapping. SHA-256 identifies the exact bytes audited, not who wrote them.

**How a match works.** NFC normalization plus whitespace collapse; spelling, punctuation, case, dashes, accents, and word order are otherwise significant. No fuzzy completion, automatic OCR correction, translation, or ellipsis expansion. Layout and line wraps are not semantic structure. No match can span a physical page boundary. Offsets count Unicode code points from zero in each normalized, trimmed page, not bytes, original character indices, PDF coordinates, or printed line numbers. In the requested scope a unique canonical substring gives `quote_located`; `match_form` distinguishes original literal substring from normalized-only. This is substring matching, not linguistic verification. A nonempty canonical quote with fewer than eight Unicode letters/digits gets the advisory `quote_warnings: ["short_quote"]`. If a returned hit starts or ends inside an ASCII alphanumeric/underscore token (e.g. "7" in "087"), `ascii_token_fragment` is added. These are deliberately conservative hints, not universal word segmentation for all languages or judgments of semantic strength. They do not alter location status or exit code; inspect the original context and request a more distinctive direct quote when appropriate. On a specified page, repetition on other pages does not invalidate a unique hit on that page.

| Status | What to do |
| --- | --- |
| `quote_located` | Check context yourself; even a unique exact hit is not an endorsement of the claim. |
| `ambiguous_quote` | More than one occurrence in scope; supply a verified page or a more distinctive, authorized quote. |
| `wrong_page` | Quote absent at requested location but present elsewhere. Inspect candidate pages, edition and physical-versus-printed numbering. |
| `page_out_of_range` / `not_in_snapshot` | Check extraction, edition and completeness. Do not infer nonexistence or fabrication. |
| `no_quote` / `missing_snapshot` | The record lacks direct wording or authorized local evidence. For paraphrases review the source manually. |
| `cross_page_quote` | The provided quote contains a page break. Audit its two fragments separately and manually verify their continuity. |

The JSON report omits source passages, claim text, file paths and URL strings. Each record always carries `semantic_support: not_assessed`. Reports still reveal source aliases, fingerprints and locators: use non-sensitive citation/source IDs and share only as authorized. At most 8 positions per record are returned; `more_locations` is true only if additional candidates exist. Exit **0** = all submitted quotes uniquely located in scope, **1** = valid input with one or more unresolved locations, **2** = input/CLI error. Exit 0 is **not** a fact-check pass or verification of supplied URLs. Limits: 256 citations, 32 approved snapshots, 2 MiB each / 8 MiB combined, 1 MiB input JSON, and 64 MiB of source-by-citation search budget per batch.

For comparison with existing anchoring techniques: the [W3C Web Annotation Data Model](https://www.w3.org/TR/annotation-model/#text-quote-selector) distinguishes quote selection from position selection; this tool's small JSON format is **not** a W3C serialization. Its wrapping follows the [Agent Skills specification](https://agentskills.io/specification).
