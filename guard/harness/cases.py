"""The synthetic sessions the comparison harness replays, built in code from invented numbers.

A ``Case`` has sessions (each on one harness), turns (a hook event on one session, with the
records that arrived before it) and, per turn, the set of actions that is correct. Nothing here
is read from a real transcript. ``warn`` and ``block`` are the thresholds the case assumes; the
runner hands them to the guard through ``FILLGUARD_*`` so a guard is scored on behaviour.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

SID = "\x00session-id\x00"      # replaced by the session id when a record is written

NONE, WARN, BLOCK, BLIND, CONFIG = "none", "warn", "block", "blind", "config"
CLAUDE, CODEX, COPILOT = "claude-code", "codex", "copilot"
PTU, UPS = "PTU", "UPS"          # a tool-batch event, a prompt event

#: What a guard needs in order to be scored on a case. ``needs`` of a case is checked against
#: ``Guard.supports``; a guard without the feature reports ``unsupported``, not ``fail``.
F_BLOCK, F_SNOOZE, F_SCOPES, F_BLIND, F_CONFIG = "block", "snooze", "scopes", "blind", "config-notice"
ALL_FEATURES = frozenset({CLAUDE, CODEX, COPILOT, F_BLOCK, F_SNOOZE, F_SCOPES, F_BLIND, F_CONFIG})


class Raw(str):
    """A line written as it is. ``Raw(text, newline=False)`` leaves the line unterminated."""

    def __new__(cls, text, newline=True):
        obj = super().__new__(cls, text)
        obj.newline = newline
        return obj


@dataclass
class Session:
    name: str
    harness: str = CLAUDE
    model: str | None = None
    sid: str | None = None


@dataclass
class Turn:
    session: str
    event: str
    add: list = field(default_factory=list)
    agent: bool = False
    snooze: dict | None = None


@dataclass
class Case:
    number: int
    name: str
    sessions: list
    turns: list
    expect: list
    warn: int | None = 100_000
    block: int | None = None
    files: dict = field(default_factory=dict)
    needs: frozenset = frozenset()
    checks: list = field(default_factory=list)
    parity: bool = False
    custom_settings: bool = False   # settings come from files or env the case writes itself
    note: str = ""

    @property
    def default_thresholds(self) -> bool:
        return self.warn == 100_000 and self.block is None and not self.custom_settings

    @property
    def requires(self) -> frozenset:
        return frozenset(self.needs) | {s.harness for s in self.sessions}


# -- records -----------------------------------------------------------------

def _split(tokens: int) -> dict:
    cache_read = max(0, tokens - 1_010)
    return {"input_tokens": min(tokens, 10), "cache_creation_input_tokens": min(1_000, max(0, tokens - 10)),
            "cache_read_input_tokens": cache_read, "output_tokens": 50}


def claude(tokens, *, model="model-a", sidechain=False, usage=None, n=[0]) -> dict:
    n[0] += 1
    return {"type": "assistant", "isSidechain": sidechain, "uuid": "line-%d" % n[0],
            "message": {"role": "assistant", "model": model,
                        "content": [{"type": "text", "text": "filler"}],
                        "usage": usage if usage is not None else _split(tokens)}}


def claude_no_usage() -> dict:
    return {"type": "assistant", "isSidechain": False,
            "message": {"role": "assistant", "content": [{"type": "text", "text": "filler"}]}}


def claude_boundary() -> dict:
    return {"type": "system", "subtype": "compact_boundary", "content": "Conversation compacted"}


def claude_iterations(top_level: int, message_pass: int, advisor_pass: int) -> dict:
    """One response whose top-level counts add the passes (the shape that overstates fill)."""
    usage = {"input_tokens": 7, "cache_creation_input_tokens": 1_000,
             "cache_read_input_tokens": top_level - 1_007, "output_tokens": 90}
    usage["iterations"] = [
        {"type": "message", "input_tokens": 3, "cache_creation_input_tokens": 1_000,
         "cache_read_input_tokens": message_pass - 1_003, "output_tokens": 40},
        {"type": "advisor_message", "input_tokens": advisor_pass, "cache_creation_input_tokens": 0,
         "cache_read_input_tokens": 0, "output_tokens": 60}]
    return claude(0, usage=usage)


def codex(last_input, *, cached=0, total_input=None, null_info=False, window=272_000) -> dict:
    info = None
    if not null_info:
        info = {"last_token_usage": {"input_tokens": last_input, "cached_input_tokens": cached,
                                     "output_tokens": 20, "total_tokens": last_input + 20},
                "total_token_usage": {"input_tokens": total_input or last_input,
                                      "cached_input_tokens": cached, "output_tokens": 20},
                "model_context_window": window}
    return {"type": "event_msg", "payload": {"type": "token_count", "info": info, "rate_limits": None}}


def codex_model(model: str) -> dict:
    return {"type": "turn_context", "payload": {"model": model}}


def copilot(tokens, *, model="model-c", origin=SID, n=[0]) -> dict:
    n[0] += 1
    return {"type": "session.usage_record", "id": "rec-%d" % n[0], "timestamp": "2000-01-01T00:00:%02dZ" % (n[0] % 60),
            "data": {"usage": {"inputTokens": tokens, "maxPromptTokens": 168_000, "model": model,
                               "accounting": {"sourceSessionId": origin, "usageId": "u-%d" % n[0], "sequence": n[0]}}}}


def copilot_noise() -> dict:
    return {"type": "session.event", "data": {"note": "no usage here"}}


def encode(record, sid: str) -> str:
    """One line of a session file (with its newline unless the record is ``Raw(..., newline=False)``)."""
    if isinstance(record, Raw):
        return str(record).replace(SID, sid) + ("\n" if record.newline else "")
    return json.dumps(record).replace(json.dumps(SID)[1:-1], json.dumps(sid)[1:-1]) + "\n"


# -- checks ------------------------------------------------------------------
# A check receives the run context (``root``, ``state_dir``, ``outputs``, ``created``) and
# returns a problem text, or ``None``.

def check_text_has(*fragments):
    def check(ctx):
        text = " ".join(ctx.outputs).lower()
        missing = [f for f in fragments if f.lower() not in text]
        return "output lacks %s" % ", ".join(repr(m) for m in missing) if missing else None
    return check


def check_hostile(ids):
    def check(ctx):
        names = ctx.state_names()
        bad = [n for n in names if not re.fullmatch(r"fillguard-[0-9a-f]{16}(\.snooze)?\.json", n)]
        if bad:
            return "state file names are not hex keys: %r" % bad[:2]
        stray = ctx.stray_paths()
        if stray:
            return "files outside the state folder: %r" % stray[:3]
        text = "\n".join(ctx.outputs)
        for each in ids:
            if each and len(each) > 6 and each in text:
                return "an output holds a raw session id (%d characters)" % len(each)
        return None
    return check


# -- the list ----------------------------------------------------------------

def _seq(fills, event=PTU, harness_record=claude, session="main") -> list:
    return [Turn(session, event, [harness_record(f)]) for f in fills]


def build() -> list:
    cases = []
    main = [Session("main")]

    def add(*args, **kw):
        cases.append(Case(len(cases) + 1, *args, **kw))

    add("plain-below", main, _seq([20_000, 60_000, 99_999]), [{NONE}] * 3)
    add("plain-crossing", main, _seq([90_000, 100_000, 110_000, 124_999, 125_000, 130_000]),
        [{NONE}, {WARN}, {NONE}, {NONE}, {WARN}, {NONE}])
    add("dip-recross", main, _seq([100_000, 40_000, 105_000]), [{WARN}, {NONE}, {WARN}])
    loop = [50_000 + 3_000 * i for i in range(30)]
    first = next(i for i, f in enumerate(loop) if f >= 100_000)
    second = next(i for i, f in enumerate(loop) if f >= loop[first] + 25_000)
    add("tool-loop-long", main, _seq(loop),
        [{WARN} if i in (first, second) else {NONE} for i in range(30)],
        note="warns at the first event at or over 100k and once more after 25k of growth")
    add("helper-iterations", main, [Turn("main", UPS, [claude_iterations(452_912, 227_001, 225_911)])],
        [{WARN}], block=250_000)
    add("zero-usage", main, [Turn("main", PTU, [claude(150_000)]),
                             Turn("main", PTU, [claude(0, usage={"input_tokens": 0, "cache_creation_input_tokens": 0,
                                                                  "cache_read_input_tokens": 0, "output_tokens": 0})]),
                             Turn("main", PTU, [claude(160_000)])], [{WARN}, {NONE}, {NONE}])
    add("compaction", main, [Turn("main", PTU, [claude(130_000)]), Turn("main", PTU, [claude_boundary()]),
                             Turn("main", PTU, [claude(30_000)]), Turn("main", PTU, [claude(105_000)])],
        [{WARN}, {NONE}, {NONE}, {WARN}])
    add("sidechain-and-agent", main, [Turn("main", PTU, [claude(60_000), claude(180_000, sidechain=True)]),
                                      Turn("main", PTU, [claude(150_000)], agent=True)], [{NONE}, {NONE}])
    add("malformed", main, [Turn("main", PTU, [claude(120_000)]),
                            Turn("main", PTU, [Raw("}{ not json"), Raw("\x01\x02 garbage")]),
                            Turn("main", PTU, [Raw('{"type": "assistant", "message": {"usage": {"input_tok', newline=False)])],
        [{WARN}, {NONE}, {NONE}])
    add("blind", main, [Turn("main", PTU, [claude_no_usage() for _ in range(25)]),
                        Turn("main", PTU, [claude_no_usage()])], [{BLIND}, {NONE}], needs=frozenset({F_BLIND}))
    hostile = ["$(touch X)", "../../x", "line one\nline two", "h" * 5_000]
    add("hostile-session-id", [Session("h%d" % i, sid=each) for i, each in enumerate(hostile)],
        [Turn("h%d" % i, UPS, [claude(120_000)]) for i in range(len(hostile))], [{WARN}] * len(hostile),
        checks=[check_hostile(hostile)])
    add("warn-above-block", main, [Turn("main", PTU, [claude(120_000)]), Turn("main", PTU, [claude(121_000)]),
                                   Turn("main", PTU, [claude(122_000)])],
        [{CONFIG}, {WARN}, {NONE}], warn=300_000, block=200_000, needs=frozenset({F_CONFIG}),
        custom_settings=True)
    add("default-never-blocks", main, _seq([120_000, 200_000, 300_000, 400_000], event=UPS), [{WARN}] * 4)
    add("block-optin", main, [Turn("main", PTU, [claude(100_000)]), Turn("main", PTU, [claude(120_000)]),
                              Turn("main", PTU, [claude(130_000)]), Turn("main", PTU, [claude(200_000)]),
                              Turn("main", UPS, [])],
        [{WARN}, {NONE}, {WARN}, {WARN}, {BLOCK}], block=200_000, needs=frozenset({F_BLOCK}))
    abc = [Session("A"), Session("B"), Session("C")]
    add("snooze", abc, [Turn("A", UPS, [claude(150_000)], snooze={"off": True}),
                        Turn("B", UPS, [claude(150_000)]),
                        Turn("C", UPS, [claude(120_000)], snooze={"extend": 50_000}),
                        Turn("C", UPS, [claude(150_000)])],
        [{NONE}, {WARN}, {NONE}, {WARN}], needs=frozenset({F_SNOOZE}))
    add("window-independent", main, [Turn("main", PTU, [claude(120_000)])], [{WARN}],
        files={".claude/settings.json": '{"autoCompactWindow": 200000}\n',
               "{cfg}/{state}/context-window": "200000\n"})
    cx = [Session("main", CODEX)]
    add("codex-plain", cx, [Turn("main", PTU, [codex(f)]) for f in (50_000, 100_000, 110_000)],
        [{NONE}, {WARN}, {NONE}], checks=[check_text_has("Codex")])
    add("codex-cached-included", cx, [Turn("main", PTU, [codex(60_000, cached=55_000)]),
                                     Turn("main", PTU, [codex(100_000, cached=95_000)])], [{NONE}, {WARN}])
    add("codex-cumulative", cx, [Turn("main", UPS, [codex(227_001, total_input=452_912)])], [{WARN}],
        block=250_000, needs=frozenset({F_BLOCK}))
    add("codex-block-optin", cx, [Turn("main", PTU, [codex(260_000)]), Turn("main", UPS, [])],
        [{WARN}, {BLOCK}], block=250_000, needs=frozenset({F_BLOCK}))
    add("codex-null-info", cx, [Turn("main", PTU, [codex(120_000)]),
                               Turn("main", PTU, [codex(0, null_info=True)])], [{WARN}, {NONE}])
    par = [Session("claude", CLAUDE), Session("codex", CODEX), Session("copilot", COPILOT)]
    fills = [90_000, 100_000, 110_000, 124_999, 125_000, 130_000]
    turns, expect = [], []
    for fill, want in zip(fills, [NONE, WARN, NONE, NONE, WARN, NONE]):
        for session, record in (("claude", claude), ("codex", codex), ("copilot", copilot)):
            turns.append(Turn(session, PTU, [record(fill)]))
            expect.append({want})
    add("parity", par, turns, expect, parity=True)
    sonnet, opus = Session("sonnet", model="claude-sonnet-x"), Session("opus", model="claude-opus-x")
    add("per-model-override", [sonnet, opus],
        [Turn("sonnet", PTU, [claude(70_000, model="claude-sonnet-x")]),
         Turn("opus", PTU, [claude(70_000, model="claude-opus-x")])], [{WARN}, {NONE}],
        files={"{cfg}/fillguard.json": json.dumps(
            {"version": 1, "models": {"claude-sonnet-*": {"warn_tokens": 60_000}}})},
        needs=frozenset({F_SCOPES}), custom_settings=True)
    add("per-harness-override", [Session("cx", CODEX), Session("cc", CLAUDE)],
        [Turn("cx", PTU, [codex(90_000)]), Turn("cc", PTU, [claude(90_000)])], [{WARN}, {NONE}],
        files={"{cfg}/fillguard.json": json.dumps(
            {"version": 1, "harnesses": {"codex": {"warn_tokens": 80_000}}})},
        needs=frozenset({F_SCOPES}), custom_settings=True)
    combined = {"version": 1, "settings": {"warn_tokens": 60_000},
                "harnesses": {"codex": {"warn_tokens": 80_000}},
                "models": {"gpt-*": {"warn_tokens": 70_000}},
                "harness_models": {"codex": {"gpt-5": {"warn_tokens": 90_000}}}}
    add("combined-scope", [Session("five", CODEX), Session("four", CODEX), Session("other", CODEX)],
        [Turn("five", PTU, [codex_model("gpt-5"), codex(85_000)]),
         Turn("four", PTU, [codex_model("gpt-4"), codex(75_000)]),
         Turn("other", PTU, [codex_model("o-x"), codex(75_000)])], [{NONE}, {WARN}, {NONE}],
        files={"{cfg}/fillguard.json": json.dumps(combined)},
        needs=frozenset({F_SCOPES}), custom_settings=True)
    add("invalid-scope", main, [Turn("main", PTU, [claude(120_000)]), Turn("main", PTU, [claude(121_000)])],
        [{CONFIG}, {NONE}], checks=[check_text_has("context at 120,000 tokens")],
        note="the warning that is due comes in the same output as the refusal",
        files={"{cfg}/fillguard.json": json.dumps(
            {"version": 1, "models": {"claude-*": {"warn_tokenz": 1}}})},
        needs=frozenset({F_CONFIG}), custom_settings=True)
    cp = [Session("main", COPILOT)]
    add("copilot-plain", cp, [Turn("main", PTU, [copilot(f)]) for f in (50_000, 100_000, 110_000)],
        [{NONE}, {WARN}, {NONE}], checks=[check_text_has("Copilot")])
    add("copilot-other-session-record", cp,
        [Turn("main", PTU, [copilot(60_000)]), Turn("main", PTU, [copilot(180_000, origin="another-session")])],
        [{NONE}, {NONE}])
    add("copilot-no-reading", cp, [Turn("main", PTU, [copilot_noise() for _ in range(25)]),
                                   Turn("main", PTU, [copilot_noise()])], [{BLIND}, {NONE}],
        needs=frozenset({F_BLIND}), checks=[check_text_has("no fill reading for copilot")])
    return cases
