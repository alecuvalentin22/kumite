# Charter: <feature>

Only the main session changes this file. Every change gets a line under Changes.

Kit: <the kit version the main session started on>

## Goal

<what the feature is for, in a few lines>

## Completion condition

<the observable state that means the feature is finished>

## Exit condition

<when to stop even if the goal is not met: a budget, a date, or a number of failed rounds>

## Constraints

- <a hard rule the work must keep, for example: no new dependency>

## Limits

- Most units running at once: <number; with none named, one at a time>
- Load limit: <1-minute load average; with none named, the number of CPU cores>
- Token cap per unit: <whole number, or "none">
- Dollar cap per unit: <number, or "none">
- Total token cap: <whole number, or "none">
- Total dollar cap: <number, or "none">
- Expected run tokens: <whole number, or "none">
- Expected run dollars: <number, or "none">
- Token cap for <unit>: <whole number; optional, one line per unit that differs>
- Agora: <base URL (loopback), project, main-session participant, owner; omit the line to run without Agora; only the owner adds `approved <date> <endpoint>` for a remote endpoint>
- Decides: "<the owner's words, verbatim>" | <YYYY-MM-DD> | <who decides; omit the line if the owner handed no decisions over>

## Scope

Files this feature may change. No other feature's charter lists them.

- `<path>`

## Changes

- <YYYY-MM-DD>: <what changed>. Reason: <why>. Decided by: <who>.
