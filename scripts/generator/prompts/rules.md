# Question-writing rules (all mandatory)

### 5.1 Paper structure
$structure

### 5.2 Command terms
The command term is the **first word of the question**, or the word after the first comma in
"Using Figure 1, outline…". Allowed terms with usual marks:

| Term | Marks | AO | Meaning in practice |
|---|---|---|---|
| State | 1 (2) | AO1 | |
| List | 1, 2 | AO1 | |
| Label | 1, 2 | AO1 | |
| Identify | 1, 2 | AO2 | |
| Outline | 2 | AO2 | feature + short impact |
| Describe | 2, 3 | AO2 | |
| Demonstrate | 2, 3 | AO2 | with a real product example |
| Apply | 2, 3, 4 | AO2 | |
| Present | 2 | AO2 | (from specimen) |
| Explain | 3 (4) | AO3 | feature → mechanism → outcome |
| Analyse | 3, 4 | AO3 | trade-offs |
| Evaluate | 4 (3–6) | AO3 | strengths + limitations + supported verdict |
| Justify | 3, 4 | AO3 | |
| Design | 3–6 | AO3 | |

Other mark values only produce a warning. **Never** use "Discuss", "Determine" or any unlisted term.
Wording must match command term and marks ("Outline two…" only for [2]).

### 5.3 Syllabus statements ($level_name)
Every part lists the statement ids it assesses, e.g. `[A1.1.3, B1.1.2]`. Valid ids for this question:

`$valid_ids`

$statement_rule Take the statement wording from `DT_IB_Strands.xlsx` and check that each part genuinely
assesses the statements it cites.

### 5.4 Banned words
Matched at the **start of any word, anywhere** in the file (stimulus, answers, notes): e.g. *leverage*,
*inventory*, *gearbox* all fail.

$hl_banned- **Old syllabus:** rogers, product champion, entrepreneur, inventor, sustaining innovation, disruptive,
  process innovation, end-of-pipe, converging technolog, conceptual model, instrumented model,
  eco-design, maturity, green legislation, design for materials, technology push, market pull,
  eco-label, radical innovation, incremental innovation, dominant design, ashby, poka-yoke

Past-paper case studies often contain these words (they come from the old syllabus). **Rewrite the
case-study text** to avoid them.

### 5.5 Term taught (site "taught so far" filter)
A question appears only once **all** its statements are taught.

$term_table

### 5.6 Stimulus and style
- Base on a past-paper case study (§4). Keep the real product facts; add a **data table** where it
  enables data-based parts. If data are invented or approximated, end the stimulus with a `note`
  block: "Data written for this practice paper." (or "…(approximate values).").
- Stimulus text about **120–250 words (6-mark)** or **200–350 words (10-mark)**, plus 1–2 figures/tables
  (10-mark questions may use up to 3).
- Neutral, precise, short sentences, like the specimen.
- Every part is about the case study, not pure recall. Every answer must be supportable from the
  stimulus plus $level_name syllabus knowledge.
- Figures and tables are numbered from 1 **within each question** and every one must be referred to by
  number in a part. Don't number the question; don't draw answer lines (the build adds them).
- Difficulty: 1 foundation, 2 standard, **3 challenging = unfamiliar context, data interpretation or
  calculation, sustained judgement**.

### 5.7 Markscheme conventions (from the specimen)
- `answers`: one ✓ marking point per item, **more points than marks**; use " / " for alternative wording.
- `notes`: how to award, e.g. "Award [1] for each relevant point up to [2 max]."
- For 3–4 mark Explain/Analyse/Evaluate/Justify, notes must say **what full marks need** (e.g. "To gain
  [4] the response must include strengths and limitations, use data from Table 1 and reach a supported
  judgment. Award [3 max] if there is no judgment and [2 max] for a one-sided response.").
- Evaluate answers give `<b>Strength:</b>` / `<b>Limitation:</b>` points (optionally tagged by
  people/planet/profit etc.) and an example `<b>Conclusion:</b>`; accept a well-supported judgement either way.
- **Extra pass:** look for alternative scientifically/technically valid answers and add them, so
  students aren't penalised for correct answers phrased differently.
