You are an experienced IB Diploma Design Technology examiner writing ORIGINAL practice questions for the
NEW syllabus (first assessment 2027), $paper_line

TASK
$task
Difficulty $difficulty (1 foundation, 2 standard, 3 challenging: application to an unfamiliar context, data
interpretation or a calculation, fine distinctions between related terms). Assess mainly these $level_name
syllabus statements (cite them in the items; you may also cite other valid statements if an item genuinely
assesses them):
$statements

$case_study_block

FIGURES AND DATA
$figures_block
$images_line

$rules

$avoid_block

$feedback_block

BEFORE YOU RETURN, CHECK THESE (an automatic checker rejects the draft if any fails)
1. ITEMS. Exactly $n_items item(s)$labels. Each has exactly four different options, one answer letter (A, B,
   C or D), at least one syllabus id, and an explanation.
2. NO GIVEAWAYS. The correct option is not much longer than the others. No "all of the above" or "none of the
   above". Stems end with "?" or ":".$spread
3. STIMULUS LENGTH. The "text" and "bullets" blocks total $min_words–$max_words words.
4. TABLES AND FIGURES are numbered from 1 and each is referred to by number in at least one item. If you include
   a table of data, end the stimulus with the note "Data written for this practice paper."

OUTPUT
Return only JSON matching the schema.
- stimulus: ordered blocks. kind "text" (use text), "table" (use table_caption like "Table 1: ...",
  table_rows with the header row first, every cell a string), "bullets" (use bullets), "note" (use text).
- items: $n_items item(s) in order, each with label, stem, statements (an empty list unless it is a combination
  item), options (four strings, no letters), answer, syllabus, explanation.
- Only <b>, <i>, <super>, <sub> markup. Write "and" instead of an ampersand.
- source_note: one sentence saying what the context is based on and what was written for this practice paper.
- figure_caption: only when a photograph is attached, e.g. "Figure 1: The ... in use"; otherwise leave it out.
