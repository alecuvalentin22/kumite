---
name: correct
description: Turn a repeated mistake into a check, proven on the real past case.
---

Loaded kit: 0.1.10

# Correct

A repeated mistake becomes a check, proven on the real past case.

## When to use

- The same mistake has happened more than once.
- The mistake can be detected by a script or a test.
- A real past case of it exists that you can point to.

## Steps

1. Name the mistake in one sentence.
2. Find the real past case: a commit, a file or a log where it happened.
3. Write the smallest check that fails on that case.
4. Show it failing: run it on the past case and keep the output.
5. Show it passing after the fix: apply the fix, run it again, and keep the output.
6. Record the check where the project keeps checks, so it runs from then on.

Do not invent a case. If no real past case can be found, stop and say so.

## Credit

Structure adapted from the pstack /correct skill (MIT, Copyright (c) 2026 Lauren Tan).

## Not verified

Not run in a live session. More: https://github.com/alecuvalentin22/kumite/blob/main/docs/not-verified.md
