---
name: arbiter
description: Sort every open finding after a spar that ends without a merge into four kinds, and give each kind its own next step.
---

# Arbiter

When a spar ends `merge: no`, one fresh agent sorts every open finding into four kinds, and each kind has its own next step. The lead runs it by hand; no command checks it.

## When to use

- A spar (`spar.md`) ended `merge: no` because a blocker or important finding is open.

The lead takes this route at once. It does not stop to ask the owner first. The owner is asked only for a design choice (kind c) or after the confirm cap below.

## Roles

- **Lead**: starts the arbiter, hands it the input, applies the sort, keeps `units.md` and the budget line.
- **Arbiter**: a fresh agent run. It is not the author and not a side of the spar. It is read-only and edits nothing: it runs no command that is not a read, a test run included, and names it as `could not check`; its brief says "write no files", and the lead runs the after-run compare of `conduct.md` after the run against its dispatch Intent's `files:`, as `spar.md` does for a side. Prefer a model family that is not the author's, where one is available. This is a preference, not a rule.
- **Author**: applies the replacement text. It is the same author as before, or a fresh run.
- **Confirmer**: one fresh reviewer, one side of the spar, not both.

## Input

Give the arbiter all four:

1. The pinned change: base sha and head sha.
2. The spar table.
3. Every open finding, with its number (`P1`, `P2`).
4. The brief the change was made against.

## The four kinds

The arbiter gives each open finding exactly one kind.

- **(a) Real and small.** It gives the exact replacement text: the file, the old lines, the new lines. It reads the base lines around the place and checks by meaning that the new text does not contradict them.
- **(b) Outside the change's own lines**, and not a contradiction with them. It becomes a new unit (`split.md`), with a proposed owner unit.
- **(c) A design choice.** It becomes one owner question: the options and a recommendation; also a departure that the brief orders with no owner's decision, and a finding whose fix would start or widen a departure; never (a).
- **(d) Wrong.** It quotes the line that disproves the finding, with file and place.

Replacement text belongs to kind (a) only. The arbiter writes no text for (b), (c) or (d); if it does, the lead ignores that text.

## Answer form

One line per finding, in number order, starting `Pn (a)`, `Pn (b)`, `Pn (c)` or `Pn (d)`, then the reason or the quote. A finding that is part (a) and part (d) is split into two numbers first.

One exception: under a `Pn (a)` line, the replacement text may follow as a fenced block. Every other answer is those lines and nothing more.

## Steps

1. **Pin and brief.** Start the arbiter with the input above and this answer form. Save its answer to a file and note its cost (see "Cost").
2. **Check the answer.** One line per open number, every number answered once. A missing number means the arbiter runs again with the missing ones.
3. **Apply.** If there is any (a), the author (its brief, a fresh author's too, carries the "Intent lines" section of `kit/agents/implementer.md` and names its record) applies every (a) text unchanged, as a new commit; for a spec draft, as a new pinned copy (`spar.md` step 1). It changes nothing else.
4. **Confirm.** One fresh reviewer, one side only, reads the new diff only, plus the line each (d) quote names, and answers: each applied `Pn` closed or not closed, each (d) quote `holds` or `disputed`, plus new findings limited to the delta's lines. For the pattern question alone the confirmer may read examples beyond the delta; its findings stay on the delta's lines. A new contradiction with base text counts as a finding. With no (a), it answers the (d) quotes only, not the four questions; with no (a) and no (d), skip this step.
5. **Route the rest.** Put every (b) into `units.md` as a new `planned` unit. Ask every (c) as `conduct.md` "Questions for the owner" says. A (d) closes when the raiser's own later answer does not dispute the quote, or the confirm answers `holds` for it. Silence closes nothing.
6. **Merge rule.** After a passing or skipped confirm the unit may merge only if every open (c) has the owner's decision or the owner marked it not blocking. The owner merges on their own word, as `spar.md` says.

## Sibling units

One arbiter may cover several sibling units of one chain at once. It then says which unit owns each item. Each spar numbers from `P1`, so every answer line starts with the source unit, as `A1 P3 (a)`, and step 2 counts numbers per source unit. It also checks whether a sibling's text already meets a finding, because a sibling's spar copy may not hold that text. Pin every sibling's head sha.

## Rules

- **Confirm cap.** If the confirm fails, the arbiter route runs once more on the new open findings, unless the chain has had its 8 reviews (`split.md`, chain budget). A second failed confirm on the same delta stops the unit. The same delta means the unit's arbiter fixes taken together: a confirm on the rerun's new commit counts, and so does a quote-only confirm with no new commit. The lead goes to the owner in 5 lines or fewer.
- **Rounds and the merge rule.** The arbiter route, its applied fix commits and its confirms are not rounds under `split.md` or the "Rounds" section of `quick-lane.md`: the spar that ended `merge: no` is the round, and the cap above is this route's own limit. A confirm answer must end with one `VERDICT:` line. A confirm that ends `VERDICT: PASS` on the new head is that head's review for the merge rule in `quick-lane.md`. They still count toward the chain's 8 reviews (`split.md`, chain budget).
- A finding that comes back each round with moving numbers, such as a hand-counted sum, is not fixed with new arithmetic. Replace it with a computed check or a test.
- The arbiter never overrules the owner and never starts a spar.
- Silence on a number is "no answer", never agreement.

## Cost

In one trial an arbiter run used about 94k tokens and took about 4 minutes. Record each arbiter run and each confirm run with its figure as `conduct.md`'s budget line says: "unknown" where the harness shows none.

## Not for

- A spar that ended `merge: yes`.
- A change that cannot be pinned.
- A finding the owner has already decided.

## Not verified

This text is new and has not been run. The chain count and the confirm as batch evidence (`integrate.md`) were not run live. Nothing checks the after-run compare (its limits: `conduct.md`, "Not verified").
