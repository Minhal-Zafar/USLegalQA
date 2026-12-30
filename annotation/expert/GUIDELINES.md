# Expert validation of USLegalQA answers: annotation guidelines

## Purpose

USLegalQA contains question-answer pairs about US Supreme Court majority opinions (2005–2023). A language model wrote the questions and answers. Each answer comes with a supporting span, a passage the model quoted from the opinion that has been checked to appear in the opinion word for word.

The spans are verified. **The answers are not.** We need two legally trained annotators to judge, independently, whether the answers are right.

## What you receive

`annotator_A.csv` or `annotator_B.csv`: 400 pairs, at most one per opinion, drawn at random with question types in the dataset's proportions.

| Column | Content |
|---|---|
| `item` | Item number. |
| `case_name`, `citation`, `date_decided`, `opinion_link` | The case. If the link does not open the opinion, find it by citation. |
| `question_type` | `holding`, `legal_principle`, `facts`, `procedural` or `outcome`. |
| `question`, `answer` | The pair to assess. |
| `supporting_span` | The passage quoted from the opinion as evidence. |
| `context` | About 900 characters of the opinion on each side of the span. |

Read the question, the answer and the span, then consult the context and, where needed, the full opinion.

## Ratings

Give each item three ratings on a 0–2 scale.

**correctness**: is the answer a correct statement of what the Court said or did, judged against the **whole opinion**?
- `2` Correct. Nothing a lawyer would object to.
- `1` Partly correct: the core is right, but there is a minor error, an overstatement, or imprecise legal language.
- `0` Incorrect: wrong on the main point, attributes a view the Court rejected, or confuses the majority with another opinion.

**support**: is everything the answer asserts supported by the **supporting span** alone?
- `2` Fully supported by the span.
- `1` Partly supported: some of it needs other parts of the opinion (this can still be correct).
- `0` Not supported by the span, or contradicted by it.

**completeness**: does the answer fully answer the question asked?
- `2` Complete.
- `1` Answers the question but leaves out an element a lawyer would expect (for example, one prong of a test, or the disposition).
- `0` Does not answer the question asked.

**question_problem** (optional): enter `ambiguous`, `unanswerable` or `trivial` if the question itself is defective. Rate the answer anyway.

**note**: required whenever any rating is 0. Optional otherwise.

## Rules

- Work independently and do not discuss items with the other annotator until both of you have finished.
- Do not use AI tools to make or check judgements.
- Judge the answer as written; do not reward a good question or penalise a clumsy one.
- Concurring and dissenting opinions are not part of the dataset. An answer that states a dissent's view as the Court's is incorrect (`0`).
- Expect about two minutes per item, so roughly 13–15 hours in total. Short sessions work better than one long one.

## Afterwards

Return the CSV with only the rating columns filled in. Agreement is reported as quadratic-weighted Cohen's kappa for each scale (`python -m uslegalqa.annotation agree expert`). Items where the two of you differ are then adjudicated, by discussion or by a third annotator. The paper will report the share rated `2` on each scale with 95% intervals, together with the agreement figures.
