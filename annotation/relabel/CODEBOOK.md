# Blind relabelling of 178 rejected quotations: codebook

## Background

A question-answer generator was asked to quote a supporting passage word for word from a US Supreme Court opinion. In 178 cases the quotation it gave did not match the source exactly. Your task is to decide **why** each one fails to match.

Work alone and do not discuss cases with the other rater until you have both finished. You are not told how anyone else classified these cases, and that is deliberate.

## What you receive

`rater_A.csv` or `rater_B.csv` (open it in Excel). Each row is one case:

| Column | Content |
|---|---|
| `blind_id` | Case number. Use it when you refer to a case. |
| `case_name`, `question` | Context only. |
| `quotation` | The text the generator presented as a verbatim quotation. |
| `where_it_diverges` | A mechanical aid. It lists the source text that sits between the parts of the quotation found word for word, and says how many quoted characters could not be found in order. It is produced by a simple string-matching program and makes no judgement. |
| `source_window` | The full source text the generator was given. **Judge against this.** |
| `class` | Your verdict: enter exactly one class name from the list below. |
| `note` | Optional. Use it when a case is borderline or seems to fit two classes. |

## Classes

Pick the first class in this list that applies. The list runs from most serious to least serious, so a quotation with both a fabricated phrase and a dropped citation is `fabrication`.

| Class | Use when |
|---|---|
| `fabrication` | The quotation contains wording that is not in the source, so the meaning is the generator's, not the Court's. |
| `misquotation` | All the words occur in the source, but they are spliced or reordered so the quotation misrepresents what the source says. |
| `from_memory` | The text is accurate Court language, but it is not in the source window: the generator supplied it from elsewhere. |
| `unmarked_omission` | Words verbatim and in order, but running text of the Court's own reasoning is skipped with no ellipsis ("..."). |
| `citation_omitted` | Words verbatim and in order, but only an inline citation (for example "See Smith v. Jones, 500 U. S. 1 (1990)") is skipped with no ellipsis. |
| `page_furniture` | Words verbatim and in order, interrupted in the source only by a running header, page number, case caption or footnote. |
| `encoding_artefact` | The only difference is a character-encoding artefact, for example "§" stored as a control character, or mojibake dashes or quotation marks. |

Editorial brackets, for example "[T]he", count as ordinary quoting convention and are not a failure by themselves.

## After you finish

Return the CSV unchanged apart from the `class` and `note` columns. Agreement between the two raters, and between each rater and the original classification, is computed with Cohen's kappa (`python -m uslegalqa.annotation agree relabel`). Disagreements are then resolved by discussion, and the resolved label is recorded alongside the original.
