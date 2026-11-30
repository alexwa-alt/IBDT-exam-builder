# Paper 1 (multiple choice) rules (all mandatory)

### 1. Paper structure
$structure

### 2. Writing each item
- One mark each. The stem asks one clear question and ends with "?" (or ":" when the options complete it).
- **Exactly four options**, written without the letters (code prints A–D). **One best answer** that an examiner
  can defend from the syllabus; the other three are wrong for a reason you can state.
- **Distractors are plausible**: common misconceptions, confusions between related syllabus terms (e.g.
  observation and interview, compressive and tensile strength, design for assembly and design for disassembly),
  or results of a typical calculation slip. Never silly or joke options.
- **No cues**: the options are similar in length, grammar and detail; the correct option is not the longest or
  the most qualified; options don't overlap or contain one another; no "all of the above", "none of the above"
  or "both A and B". Put numerical options in order.
- Vary the position of the correct answer; in a set, spread the answers across A–D.
- **Combination items** (as in the specimen): list 3 statements in `statements` (printed I, II, III) and make
  the options combinations such as "I and II only", "I and III only", "II and III only", "I, II and III".
- **Calculation items** are welcome (a calculator is allowed): percentages, ratios, gear ratios, percentiles,
  costs, material quantities. The distractors are the results of likely mistakes.
- Items in a set **need the case study**: refer to its tables and figures by number ("Using Table 1, …",
  "…shown in Figure 1"). Items in a set are independent: the answer to one doesn't give away another.
- Use the 2027 syllabus terms exactly as the statements word them.

### 3. Syllabus statements ($level_name)
Every item lists the statement ids it assesses, e.g. `[A1.1.3]`. Valid ids for this question:

`$valid_ids`

$statement_rule Check that each item genuinely assesses the statement it cites.

### 4. Banned words
Matched at the **start of any word, anywhere** (stimulus, stems, options, explanations).

$hl_banned- **Old syllabus:** rogers, product champion, entrepreneur, inventor, sustaining innovation, disruptive,
  process innovation, end-of-pipe, converging technolog, conceptual model, instrumented model,
  eco-design, maturity, green legislation, design for materials, technology push, market pull,
  eco-label, radical innovation, incremental innovation, dominant design, ashby, poka-yoke

### 5. Term taught (site "taught so far" filter)
A question appears only once **all** its statements are taught.

$term_table

### 6. Stimulus and style
- A set's case study is about **80–300 words** of text (tables, captions and the note don't count), plus tables
  of data where items use them. A stand-alone question has at most about 120 words of context, often none.
- If data are invented or approximated, end the stimulus with a `note` block: "Data written for this practice
  paper."
- Neutral, precise, short sentences, like the specimen.

### 7. Explanation (for teachers)
For every item, `explanation` says in one to three sentences why the answer is right and why each distractor is
wrong (show the working for a calculation).
