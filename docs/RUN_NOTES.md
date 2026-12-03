# Run notes (Claude, provisional)

Automatic summary of runs, for reference. Your own labelled notes go in `docs/NOTES.md`.

These counts are from a **provisional exact-match check**, not the human-owned scorer. Numbers are
compared exactly, flags case-insensitively, and units after Unicode NFKC normalisation with `^`
and spaces removed. They will be re-scored once `score/score.py` exists.

## slice_v1: easy preset, 20 tasks × 3 models (2026-12-03, $0.08)

- All three models got every task right once unit spelling is normalised.
- Gemini returned 4 empty replies, a provider glitch that succeeded on retry. Empty replies
  are now retried and never cached.
- Unit spelling varies between models; `score/normalise.py` must treat these as equal:
  - `10³/μL` written with the Greek mu U+03BC (Gemini, Qwen), while the report prints the
    micro sign U+00B5
  - `10^3/µL` (Gemma)

## layout_v1: sweep from `medium_clean`, 216 tasks × 3 models (2026-12-03, $0.69)

12 records × 9 variants × 2 question types (value_lookup, flag_lookup). The validator kept all
216 tasks. No reply was empty and none failed to parse.

| variant | gemini-3.1-pro | qwen3-vl-235b | gemma4-26b |
|---|---|---|---|
| all | 216/216 | 207/216 | 213/216 |
| value_lookup | 108/108 | 107/108 | 107/108 |
| flag_lookup | 108/108 | 100/108 | 106/108 |
| answer is a handwritten correction | 5/5 | 4/5 | 4/5 |

Per variant, every model has 0–2 errors out of 24, which is too few to tell variants apart.

### Failure modes seen (each checked against the rendered page)

1. **Flags carried over from the same date column (Qwen).** The question was "What flag is
   shown for AST on 28 Oct 2023?" (r001008). AST is 31 with range 9–39, and no flag is
   printed. Qwen answered `H` in 6 of 9 variants. Four other cells in the 28 Oct column do
   carry an H. 6 of Qwen's 9 errors come from this one question.
2. **Reading the struck-through value instead of the correction.** r001008_n_dates-5 shows
   HDL printed as 53, struck through and corrected by hand to 50. Qwen answered 53 and
   Gemma answered 53.5. Gemini got all 5 correction questions right.
3. **Flag from a neighbouring date column.**
   - r001003_n_dates-5 (WBC): Qwen answered `H`; the expected flag is none. With 5 dates, the
     next column holds an H.
   - r001010_dpi-100 (TSH): Qwen answered `L`; the expected flag is none.
   - Gemma made two similar flag errors: r001001_n_dates-1 and r001003_dpi-100.

### Limits of this set (read before drawing conclusions)

- **Too few independent draws.** All variants of a record ask the same questions, so there
  are only 12 independent question draws per question type.
- **Clustered errors.** One question accounts for most of Qwen's errors, so per-variant
  differences are noise at this size.
- **Unbalanced flag answers.** 80 none, 21 H, 7 L: always answering "none" scores 74% on
  flag questions.
- **Too easy.** `medium_clean` is near the ceiling for all three models, so it can't
  separate them; the findings need harder conditions.
- **Corrections rarely asked.** Only 5 of 216 tasks ask about a corrected value, because
  questions don't target corrected cells on purpose.
- **Implausible values.** Some generated values are physiologically implausible (sodium 185
  mmol/L, HbA1c 2.4%), from the H/L value generator in `generate/record.py`.
