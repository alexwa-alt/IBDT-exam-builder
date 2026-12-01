"""The shapes Gemini must return (a "response schema"), written as Pydantic models.

Gemini's JSON mode is told to follow these models exactly, so the reply can be read by code instead of being
hand-written YAML. convert.py then turns a Draft into a question.yaml dictionary.
"""
from typing import Literal, Optional

from pydantic import BaseModel, Field


class Block(BaseModel):
    kind: Literal["text", "table", "bullets", "note"]
    text: Optional[str] = Field(None, description="For kind text or note")
    table_caption: Optional[str] = Field(None, description="For kind table, e.g. 'Table 1: ...'")
    table_rows: Optional[list[list[str]]] = Field(None, description="For kind table: header row first")
    bullets: Optional[list[str]] = Field(None, description="For kind bullets")


class Part(BaseModel):
    label: str
    marks: int
    command_term: str
    syllabus: list[str]
    question: str
    answers: list[str]
    notes: str


class Draft(BaseModel):
    title: str
    marks: int
    difficulty: int
    source_note: str
    stimulus: list[Block]
    parts: list[Part]
    past_paper_images: Optional[str] = Field(
        None, description="Past-paper images that would improve this question, with page numbers, if any")
    figure_caption: Optional[str] = Field(
        None, description="Only when a product photograph is attached: its caption, starting 'Figure 1: '")


class ChallengePart(BaseModel):
    label: str = Field(description="a, b, c… or an empty string when the question has a single part")
    marks: int
    command_term: str
    syllabus: list[str]
    question: str
    answers: list[str]
    notes: str
    answer_kind: Literal["lines", "box", "table"] = Field(
        description="lines (written answer), box (empty box for a drawing) or table (a grid to fill in)")
    table_columns: Optional[list[str]] = Field(None, description="For answer_kind table: column headings")
    table_rows: Optional[list[str]] = Field(None, description="For answer_kind table: row labels")
    box_height_mm: Optional[int] = Field(None, description="For answer_kind box: height, 100-180")


class ChallengeQuestion(BaseModel):
    heading: str = Field(description="e.g. 'Product analysis', 'Analyse the challenge'")
    stimulus: list[Block] = Field(description="Extra material for this question only (may be empty)")
    parts: list[ChallengePart]


class ChallengeDraft(BaseModel):
    """The HL Paper 2 design challenge: one scenario, three numbered questions worth 6, 6 and 18 marks."""
    title: str
    difficulty: int
    source_note: str
    stimulus: list[Block] = Field(description="The shared scenario, printed before the first question")
    questions: list[ChallengeQuestion]
    past_paper_images: Optional[str] = Field(
        None, description="Past-paper images that would improve this question, with page numbers, if any")
    figure_caption: Optional[str] = Field(
        None, description="Only when a product photograph is attached: its caption, starting 'Figure 1: '")


class MCQItem(BaseModel):
    label: str = Field(description="a, b, c… in a set; an empty string for a stand-alone question")
    stem: str = Field(description="The question, ending with '?' or ':'")
    statements: list[str] = Field(description="Only for a combination item: the statements printed as I, II, III "
                                              "(then options such as 'I and II only'); otherwise an empty list")
    options: list[str] = Field(description="Exactly four options, in order A, B, C, D, without the letters")
    answer: Literal["A", "B", "C", "D"]
    syllabus: list[str]
    explanation: str = Field(description="For teachers: why the answer is right and why each distractor is wrong. "
                                         "Name options by their words, never by letter (code may reorder them)")
    # Self-checks: not printed, but writing them makes the writer face the reviewer's commonest objections.
    case_study_fact: str = Field(description="The fact, number or row of the case study (or context) that a student "
                                             "must use to choose the answer. Empty only for a stand-alone item with "
                                             "no context")
    distractor_reasons: list[str] = Field(description="For each wrong option, in order: the specific misconception "
                                                      "or calculation slip that would lead a student to choose it")
    key_defence: str = Field(description="Why no other option can be argued to be correct, even by a strong student")


class MCQDraft(BaseModel):
    """Paper 1: one stand-alone multiple-choice question (one item) or a set of items on one case study."""
    title: str
    difficulty: int
    source_note: str
    stimulus: list[Block] = Field(description="The case study for a set; a short context (or empty) for one question")
    items: list[MCQItem]
    past_paper_images: Optional[str] = Field(
        None, description="Past-paper images that would improve this question, with page numbers, if any")
    figure_caption: Optional[str] = Field(
        None, description="Only when a product photograph is attached: its caption, starting 'Figure 1: '")


class MCQBatch(BaseModel):
    """Several stand-alone multiple-choice questions written in one call (each a complete one-item question)."""
    questions: list[MCQDraft]


MAJOR = ("MAJOR problems only: ones that make the question wrong, unfair, answerable without the skill it "
         "claims to test, or not fit to give students")
MINOR = "Minor problems: polish that would improve it but would not stop a teacher using it"


class Review(BaseModel):
    passed: bool = Field(description="True if there are no major problems (minor ones are fine)")
    problems: list[str] = Field(description=MAJOR)
    minor_problems: list[str] = Field(default_factory=list, description=MINOR)
    fixes: list[str]


class SetReviewItem(BaseModel):
    label: str = Field(description="The item's label: a, b, c…")
    problems: list[str] = Field(description=MAJOR + ", in this item")
    minor_problems: list[str] = Field(default_factory=list, description=MINOR)
    fixes: list[str]


class SetReview(BaseModel):
    """A Paper 1 set, reviewed item by item, so one weak item need not sink the others."""
    set_problems: list[str] = Field(description="MAJOR problems with the case study or the set as a whole (e.g. the "
                                                "stimulus is wrong, or items give each other away); empty if none")
    set_fixes: list[str]
    items: list[SetReviewItem] = Field(description="One entry per item, in order")


class MCQItems(BaseModel):
    """Replacement items for a Paper 1 set."""
    items: list[MCQItem]


class BatchReviewItem(BaseModel):
    number: int = Field(description="The question's number in the batch (1, 2, 3, …)")
    passed: bool = Field(description="True if this question has no major problems (minor ones are fine)")
    problems: list[str] = Field(description=MAJOR)
    minor_problems: list[str] = Field(default_factory=list, description=MINOR)
    fixes: list[str]


class BatchReview(BaseModel):
    reviews: list[BatchReviewItem]


class Figure(BaseModel):
    caption: str
    page: int


class CaseStudy(BaseModel):
    reference: str = Field(description="IB reference such as 26M.2.SL.TZ1.6")
    product: str
    title: str = Field(description="Short title for the product or context")
    first_page: int
    last_page: int
    text: str = Field(description="The case-study (stimulus) text, complete, with all product facts and data")
    data: str = Field(description="Any tables or numerical data in the stimulus, written out as text")
    figures: list[Figure]
    original_questions: list[str] = Field(description="The original question parts, briefly")
    suits_topics: list[str] = Field(description="New-syllabus topic ids (SL or HL) this case study could assess")


class TopicsItem(BaseModel):
    reference: str
    suits_topics: list[str]


class TopicsReply(BaseModel):
    items: list[TopicsItem]


class CaseStudyIndexItem(BaseModel):
    reference: str
    product: str
    first_page: int
    last_page: int


class CaseStudyIndex(BaseModel):
    case_studies: list[CaseStudyIndexItem]
