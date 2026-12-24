"""The context-fill guard: one test per behaviour. Temporary folders only, invented numbers.

No network, no model, no real home folder: ``Path.home`` raises while these run.
"""

from __future__ import annotations

import contextlib
import importlib
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import guard

PACKAGE = guard.__name__
cases = importlib.import_module(PACKAGE + ".harness.cases")
from guard import config, measure, registry, respond, state  # noqa: E402
from guard import claude, codex, copilot, ids  # noqa: E402,F401

SID = "session-one"


def lines(path, records, sid=SID, mode="a"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, mode, encoding="utf-8", newline="") as handle:
        for record in records:
            handle.write(cases.encode(record, sid))
    return path


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.cfg = self.tmp / "project" / ".runner"
        self.state_dir = self.cfg / "lead"
        self.transcript = self.tmp / "t.jsonl"
        home = mock.patch("pathlib.Path.home", side_effect=AssertionError("the real home folder was read"))
        home.start()
        self.addCleanup(home.stop)

    def write_config(self, data, name=None):
        path = self.cfg / (name or config.FILE_NAME)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def say(self, fill, *, event="PostToolUse", sid=SID, harness="claude-code", environ=None, extra=(), user=None,
            **payload):
        records = list(extra) + ([cases.claude(fill)] if fill is not None else [])
        lines(self.transcript, records)
        body = {"hook_event_name": event, "session_id": sid, "transcript_path": str(self.transcript)}
        body.update(payload)
        return guard.evaluate(body, harness, self.cfg, state_dir=self.state_dir, environ=environ or {}, user_file=user)


class FillRule(unittest.TestCase):
    def test_sums_the_three_input_counts(self):
        self.assertEqual(measure.claude_fill({"input_tokens": 10, "cache_creation_input_tokens": 200,
                                              "cache_read_input_tokens": 3_000}), 3_210)

    def test_absent_cache_counts_are_zero_but_input_is_required(self):
        self.assertEqual(measure.claude_fill({"input_tokens": 5}), 5)
        self.assertIsNone(measure.claude_fill({"cache_read_input_tokens": 5}))

    def test_bad_counts_make_it_unknown_not_zero(self):
        for bad in (True, -1, "7", 1.5):
            self.assertIsNone(measure.claude_fill({"input_tokens": 5, "cache_read_input_tokens": bad}))
            self.assertIsNone(measure.claude_fill({"input_tokens": bad}))

    def test_a_block_that_sums_to_zero_is_not_a_reading(self):
        self.assertIsNone(measure.claude_fill({"input_tokens": 0, "cache_read_input_tokens": 0}))

    def test_the_last_message_iteration_not_the_sum_of_passes(self):
        usage = cases.claude_iterations(452_912, 227_001, 225_911)["message"]["usage"]
        self.assertEqual(measure.claude_fill(usage), 227_001)

    def test_an_unreadable_last_iteration_is_unknown_never_the_top_level(self):
        usage = {"input_tokens": 400_000, "iterations": [{"type": "message", "input_tokens": "x"}]}
        self.assertTrue(measure.is_unreadable(usage))
        self.assertIsNone(measure.claude_fill(usage))

    def test_an_ok_reading_needs_a_count(self):
        with self.assertRaises(ValueError):
            measure.Reading(None, "x", measure.OK)
        with self.assertRaises(ValueError):
            measure.Reading(1, "x", "nonsense")


class ClaudeReader(Base):
    def read(self):
        return claude.read({"transcript_path": str(self.transcript)})

    def test_latest_response_wins(self):
        lines(self.transcript, [cases.claude(50_000), cases.claude(80_000)])
        self.assertEqual(self.read().tokens, 80_000)
        self.assertIn("Claude Code", self.read().source)

    def test_sidechain_turns_are_not_the_session(self):
        lines(self.transcript, [cases.claude(60_000), cases.claude(180_000, sidechain=True)])
        self.assertEqual(self.read().tokens, 60_000)

    def test_zero_usage_placeholder_is_skipped(self):
        zero = {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
        lines(self.transcript, [cases.claude(150_000), cases.claude(0, usage=zero)])
        self.assertEqual(self.read().tokens, 150_000)

    def test_a_compaction_with_no_response_after_it_is_unknown(self):
        lines(self.transcript, [cases.claude(150_000), cases.claude_boundary()])
        reading = self.read()
        self.assertEqual((reading.kind, reading.tokens), (measure.UNKNOWN, None))
        lines(self.transcript, [cases.claude(30_000)])
        self.assertEqual(self.read().tokens, 30_000)

    def test_garbage_and_a_cut_last_line_do_not_matter(self):
        lines(self.transcript, [cases.claude(120_000), cases.Raw("}{"), cases.Raw('{"type": "assis', newline=False)])
        self.assertEqual(self.read().tokens, 120_000)

    def test_blind_only_after_twenty_assistant_lines(self):
        lines(self.transcript, [cases.claude_no_usage() for _ in range(19)])
        self.assertEqual(self.read().kind, measure.UNKNOWN)
        lines(self.transcript, [cases.claude_no_usage()])
        self.assertEqual(self.read().kind, measure.BLIND)

    def test_no_file_or_path_is_unknown(self):
        self.assertEqual(self.read().kind, measure.UNKNOWN)
        self.assertEqual(claude.read({}).kind, measure.UNKNOWN)

    def test_a_usage_older_than_the_first_window_is_found(self):
        lines(self.transcript, [cases.claude(140_000)] + [{"type": "user", "message": "x" * 900}] * 400)
        self.assertGreater(self.transcript.stat().st_size, 300_000)
        self.assertEqual(self.read().tokens, 140_000)

    def test_the_model_is_read_and_a_placeholder_model_is_not(self):
        lines(self.transcript, [cases.claude(10_000, model="model-q")])
        self.assertEqual(self.read().model, "model-q")
        lines(self.transcript, [cases.claude(20_000, model="<synthetic>")])
        self.assertIsNone(self.read().model)


class CodexReader(Base):
    def read(self, **payload):
        return codex.read(dict({"transcript_path": str(self.transcript)}, **payload), {})

    def test_last_request_not_the_cumulative_total(self):
        lines(self.transcript, [cases.codex(227_001, total_input=452_912)])
        self.assertEqual(self.read().tokens, 227_001)
        self.assertIn("Codex", self.read().source)

    def test_cached_tokens_are_already_inside_input(self):
        lines(self.transcript, [cases.codex(100_000, cached=95_000)])
        self.assertEqual(self.read().tokens, 100_000)

    def test_null_info_is_skipped_to_the_older_figure(self):
        lines(self.transcript, [cases.codex(120_000), cases.codex(0, null_info=True)])
        self.assertEqual(self.read().tokens, 120_000)

    def test_blind_after_twenty_unusable_events(self):
        lines(self.transcript, [cases.codex(0, null_info=True) for _ in range(20)])
        self.assertEqual(self.read().kind, measure.BLIND)

    def test_the_rollout_is_found_by_session_id_under_the_codex_home(self):
        home = self.tmp / "codex"
        rollout = home / "sessions" / "2000" / "01" / "01" / ("rollout-2000-01-01T00-00-00-%s.jsonl" % SID)
        lines(rollout, [cases.codex(70_000)])
        self.assertEqual(codex.read({"session_id": SID}, {"CODEX_HOME": str(home)}).tokens, 70_000)

    def rollout_for(self, home, fill):
        rollout = home / "sessions" / "2000" / "01" / "01" / ("rollout-2000-01-01T00-00-00-%s.jsonl" % SID)
        lines(rollout, [cases.codex(fill)])
        return rollout

    def test_a_null_or_missing_transcript_path_falls_back_to_the_session_id(self):
        home = self.tmp / "codex"
        self.rollout_for(home, 90_000)
        for named in (None, "", 7, str(self.tmp / "gone.jsonl")):
            reading = codex.read({"session_id": SID, "transcript_path": named}, {"CODEX_HOME": str(home)})
            self.assertEqual(reading.tokens, 90_000, named)

    def test_a_named_rollout_with_a_figure_wins_over_the_session_lookup(self):
        home = self.tmp / "codex"
        self.rollout_for(home, 90_000)
        lines(self.transcript, [cases.codex(60_000)])
        payload = {"session_id": SID, "transcript_path": str(self.transcript)}
        self.assertEqual(codex.read(payload, {"CODEX_HOME": str(home)}).tokens, 60_000)

    def test_a_named_rollout_without_a_figure_falls_back_and_keeps_its_own_reason_if_none_is_found(self):
        home = self.tmp / "codex"
        lines(self.transcript, [cases.codex(0, null_info=True)])
        payload = {"session_id": SID, "transcript_path": str(self.transcript)}
        self.assertEqual(codex.read(payload, {"CODEX_HOME": str(home)}).kind, measure.UNKNOWN)
        self.rollout_for(home, 80_000)
        self.assertEqual(codex.read(payload, {"CODEX_HOME": str(home)}).tokens, 80_000)

    def test_an_unsafe_session_id_never_reaches_a_path(self):
        for bad in ("../x", "a/b", "a b", "", "x" * 200, None, 7):
            self.assertEqual(codex.read({"session_id": bad}, {"CODEX_HOME": str(self.tmp)}).kind, measure.UNKNOWN)

    def test_the_model_comes_from_the_turn_context(self):
        lines(self.transcript, [cases.codex_model("model-x"), cases.codex(70_000)])
        self.assertEqual(self.read().model, "model-x")


class CopilotReader(Base):
    def read(self, **payload):
        return copilot.read(dict({"copilot_events": str(self.transcript), "session_id": SID}, **payload), {})

    def test_input_tokens_already_hold_the_cache(self):
        lines(self.transcript, [cases.copilot(100_000)])
        reading = self.read()
        self.assertEqual(reading.tokens, 100_000)
        self.assertIn("Copilot", reading.source)
        self.assertEqual(reading.window, 168_000)

    def test_a_record_of_another_session_is_skipped(self):
        lines(self.transcript, [cases.copilot(60_000), cases.copilot(180_000, origin="other")])
        self.assertEqual(self.read().tokens, 60_000)

    def test_an_unreadable_latest_call_is_unknown_not_the_older_one(self):
        lines(self.transcript, [cases.copilot(60_000), cases.copilot("x")])
        self.assertEqual(self.read().kind, measure.UNKNOWN)

    def test_found_by_session_id_under_the_copilot_home(self):
        home = self.tmp / "cp"
        lines(home / "session-state" / SID / "events.jsonl", [cases.copilot(75_000)])
        self.assertEqual(copilot.read({"session_id": SID}, {"COPILOT_HOME": str(home)}).tokens, 75_000)
        self.assertEqual(copilot.read({"session_id": "../x"}, {"COPILOT_HOME": str(home)}).kind, measure.UNKNOWN)

    def test_a_session_with_events_but_no_usage_is_blind(self):
        lines(self.transcript, [cases.copilot_noise() for _ in range(25)])
        reading = self.read()
        self.assertEqual(reading.kind, measure.BLIND)
        self.assertIn("usage_record", reading.note)


class Defaults(unittest.TestCase):
    def test_shipped_values(self):
        values = config.defaults().values
        self.assertEqual((values["warn_tokens"], values["renotice_tokens"], values["block_tokens"],
                          values["enabled"], values["reset_margin_tokens"]), (100_000, 25_000, None, True, 20_000))
        self.assertFalse(config.defaults().block_active)


class Decisions(Base):
    def test_below_the_warn_point_is_silent(self):
        self.assertEqual(self.say(99_999).action, "none")

    def test_the_first_crossing_warns_with_figure_source_and_a_command(self):
        result = self.say(112_400)
        self.assertEqual(result.action, "warn")
        for part in ("112,400", "Claude Code", "snooze", "--off"):
            self.assertIn(part, result.text)
        self.assertEqual(result.figure, 112_400)

    def test_renotice_only_after_the_configured_growth(self):
        actions = [self.say(f).action for f in (100_000, 110_000, 124_999, 125_000, 130_000)]
        self.assertEqual(actions, ["warn", "none", "none", "warn", "none"])

    def test_a_tool_loop_is_not_a_warning_per_event(self):
        warns = [self.say(50_000 + 3_000 * i).action for i in range(30)].count("warn")
        self.assertEqual(warns, 2)

    def test_a_fall_below_rearms_and_a_long_fall_above_reanchors(self):
        self.assertEqual([self.say(f).action for f in (100_000, 40_000, 105_000)], ["warn", "none", "warn"])
        self.assertEqual([self.say(f).action for f in (200_000, 150_000, 170_000, 176_000)],
                         ["warn", "none", "none", "warn"])

    def test_unknown_never_resets_or_notifies(self):
        self.say(130_000)
        self.assertEqual(self.say(None, extra=[cases.claude_boundary()]).action, "none")
        self.assertEqual(self.say(131_000).action, "none")

    def test_it_never_blocks_by_default(self):
        self.assertEqual([self.say(f, event="UserPromptSubmit").action for f in (150_000, 400_000)],
                         ["warn", "warn"])

    def test_block_is_opt_in_and_only_on_a_prompt(self):
        env = {"FILLGUARD_BLOCK_TOKENS": "200000"}
        self.assertEqual(self.say(210_000, environ=env).action, "warn")
        self.assertEqual(self.say(None, environ=env, event="UserPromptSubmit").action, "block")
        again = self.say(None, environ=env, event="UserPromptSubmit")
        self.assertEqual(again.action, "block")                   # a refusal repeats on every prompt
        self.assertIn("block_tokens=200,000", again.text)

    def test_block_can_be_switched_off_while_the_number_stays(self):
        user = self.write_config({"settings": {"block_tokens": 200_000, "block": False}}, "user.json")
        self.assertEqual(self.say(250_000, event="UserPromptSubmit", user=user).action, "warn")

    def test_a_harness_without_a_confirmed_block_form_gets_a_warning(self):
        user = self.write_config({"settings": {"block_tokens": 200_000}}, "user.json")
        lines(self.tmp / "r.jsonl", [cases.copilot(250_000)])
        result = guard.evaluate({"hook_event_name": "UserPromptSubmit", "session_id": SID,
                                 "copilot_events": str(self.tmp / "r.jsonl")}, "copilot", self.cfg, user_file=user)
        self.assertEqual(result.action, "warn")
        self.assertIn("no confirmed way to refuse", result.text)

    def test_codex_blocks_only_when_opted_in_and_only_on_a_prompt(self):
        lines(self.tmp / "r.jsonl", [cases.codex(250_000)])
        sessions = iter("s%d" % n for n in range(10))               # a new session each time: no anchor to carry over

        def evaluate(event):
            body = {"session_id": next(sessions), "transcript_path": str(self.tmp / "r.jsonl"),
                    "hook_event_name": event}
            return guard.evaluate(body, "codex", self.cfg, user_file=self.cfg / "user.json")

        def run(event):
            return evaluate(event).action
        self.assertEqual(run("UserPromptSubmit"), "warn")               # no block_tokens: a warning
        self.write_config({"settings": {"block_tokens": 200_000}}, "user.json")
        self.assertEqual(run("PostToolUse"), "warn")                    # never a refusal after a tool call
        self.assertEqual(run("UserPromptSubmit"), "block")
        out = respond.hook_output(evaluate("UserPromptSubmit"), "UserPromptSubmit")
        self.assertEqual(sorted(out), ["decision", "reason"])
        self.assertEqual(out["decision"], "block")

    def test_a_subagent_call_and_a_disabled_guard_say_nothing(self):
        self.assertEqual(self.say(300_000, agent_id="a1").action, "none")
        self.assertEqual(self.say(300_000, environ={"FILLGUARD_OFF": "1"}).action, "none")
        self.assertEqual(self.say(300_000, environ={"FILLGUARD_OFF": "0"}).action, "warn")

    def test_the_off_switch_wins_over_a_malformed_sibling_variable(self):
        env = {"FILLGUARD_OFF": "1", "FILLGUARD_WARN_TOKENS": "abc", "FILLGUARD_BLOCK_TOKENS": "-1"}
        self.assertEqual(self.say(300_000, environ=env).action, "none")
        self.assertEqual(self.say(300_000, environ={"FILLGUARD_WARN_TOKENS": "abc"}).action, "config")

    def test_with_an_empty_environment_no_real_path_is_read(self):
        # ``Path.home`` raises in this class: a fallback to the real home folder would fail here.
        for harness in ("codex", "copilot"):
            for environ in ({}, None):
                result = guard.evaluate({"hook_event_name": "PostToolUse", "session_id": SID}, harness,
                                            self.cfg, state_dir=self.state_dir, environ=environ)
                self.assertEqual((result.action, result.figure), ("none", None))
        self.assertEqual(codex._candidates({"session_id": SID}, {}), [])
        self.assertIsNone(copilot._locate({"session_id": SID}, None))

    def test_the_window_is_shown_never_decisive(self):
        user = self.write_config({"settings": {"window_tokens": 200_000, "warn_text": "{figure} of {window}"}}, "user.json")
        for fill, want in ((99_999, None), (100_000, "100,000 of 200,000")):
            lines(self.transcript, [cases.claude(fill)])
            body = {"hook_event_name": "PostToolUse", "session_id": SID, "transcript_path": str(self.transcript)}
            self.assertEqual(guard.evaluate(body, "claude-code", self.cfg, state_dir=self.state_dir, user_file=user).text, want)

    def test_warn_action_none_keeps_the_state_but_says_nothing(self):
        user = self.write_config({"settings": {"warn_action": "none"}}, "user.json")
        self.assertEqual(self.say(120_000, user=user).action, "none")
        self.assertEqual(self.say(121_000).action, "none")          # the anchor is there: no notice is due

    def test_unreadable_usage_is_said_once(self):
        first = self.say(None, extra=[cases.claude_no_usage() for _ in range(25)])
        self.assertEqual(first.action, "blind")
        self.assertIn("no fill reading for claude-code", first.text)
        self.assertEqual(self.say(None, extra=[cases.claude_no_usage()]).action, "none")

    def test_a_refused_settings_file_is_said_once_then_defaults_apply(self):
        user = self.write_config({"models": {"m-*": {"warn_tokenz": 1}}}, "user.json")
        first = self.say(120_000, user=user)
        self.assertEqual(first.action, "config")
        for part in ("settings refused", str(user), "models.m-*", "warn_tokenz"):
            self.assertIn(part, first.text)
        self.assertEqual(self.say(121_000, user=user).action, "warn")          # the defaults, 100,000
        self.assertEqual(self.say(122_000, user=user).action, "none")

    def test_warn_not_below_block_is_refused_and_defaults_apply(self):
        result = self.say(120_000, environ={"FILLGUARD_WARN_TOKENS": "300000", "FILLGUARD_BLOCK_TOKENS": "200000"})
        self.assertEqual(result.action, "config")
        self.assertIn("FILLGUARD_BLOCK_TOKENS", result.text)


class Sessions(Base):
    def test_the_state_file_name_is_a_hash_and_nothing_else_is_written(self):
        hostile = ["$(touch X)", "../../x", "a\nb", "h" * 5_000]
        for each in hostile:
            result = self.say(120_000, sid=each)
            self.assertEqual(result.action, "warn")
            self.assertRegex(result.key, r"^[0-9a-f]{16}$")
            self.assertNotIn(each, result.text)
        names = sorted(p.name for p in self.state_dir.iterdir())
        self.assertEqual(len(names), 4)
        for name in names:
            self.assertRegex(name, r"^fillguard-[0-9a-f]{16}\.json$")
        self.assertFalse([p for p in self.tmp.rglob("*") if p.name in ("X", "x")])

    def test_a_payload_with_only_a_rollout_path_keys_on_that_whole_path(self):
        one = guard.evaluate({"rollout_path": "/a/proj1/rollout-1.jsonl"}, "codex", self.cfg,
                             state_dir=self.state_dir, environ={})
        two = guard.evaluate({"rollout_path": "/b/proj2/rollout-1.jsonl"}, "codex", self.cfg,
                             state_dir=self.state_dir, environ={})
        again = guard.evaluate({"rolloutPath": "/a/proj1/rollout-1.jsonl"}, "codex", self.cfg,
                               state_dir=self.state_dir, environ={})
        self.assertNotEqual(one.key, two.key)
        self.assertEqual(one.key, again.key)
        self.assertNotEqual(one.key, ids.session_key(None))

    def test_keep_state_false_writes_nothing_and_the_command_says_so(self):
        result = self.say(120_000, sid="a")
        self.assertEqual(result.action, "warn")
        before = sorted(p.name for p in self.state_dir.iterdir())
        fresh = self.tmp / "fresh-cfg"
        body = {"hook_event_name": "PostToolUse", "session_id": "z", "transcript_path": str(self.transcript)}
        off = guard.evaluate(body, "claude-code", fresh, environ={}, keep_state=False)
        self.assertEqual(off.action, "warn")
        self.assertIn("keeps no state", off.text)
        self.assertNotIn("--state-dir", off.text)
        self.assertFalse((fresh / "state").exists())
        self.assertEqual(sorted(p.name for p in self.state_dir.iterdir()), before)

    def test_keep_state_false_ignores_an_explicit_state_dir(self):
        self.say(120_000, sid="a")
        before = sorted(p.name for p in self.state_dir.iterdir())
        self.assertTrue(before)
        body = {"hook_event_name": "PostToolUse", "session_id": "q", "transcript_path": str(self.transcript)}
        off = guard.evaluate(body, "claude-code", self.cfg, state_dir=self.state_dir, environ={}, keep_state=False)
        self.assertEqual(off.action, "warn")
        self.assertIn("keeps no state", off.text)
        self.assertEqual(sorted(p.name for p in self.state_dir.iterdir()), before)

    def test_the_cli_refuses_no_state_with_state_dir(self):
        from guard import cli
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            cli.main(["hook", "--harness", "claude-code", "--no-state", "--state-dir", str(self.state_dir)])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("cannot be used together", err.getvalue())

    def test_the_cli_refuses_no_state_with_an_empty_state_dir(self):
        from guard import cli
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            cli.main(["hook", "--harness", "claude-code", "--no-state", "--state-dir", ""])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("cannot be used together", err.getvalue())

    def test_the_key_is_the_path_the_reader_reads(self):
        seen = []
        real = codex.read

        def spy(payload, environ):
            seen.append(payload.get("rollout_path"))
            return real(payload, environ)

        entry = registry.get("codex")._replace(read=spy)
        rollout, other = os.path.abspath("r.jsonl"), os.path.abspath("other.jsonl")
        events, copilot = os.path.abspath("events.jsonl"), os.path.abspath("c.jsonl")
        payload = {"rollout_path": rollout, "transcript_path": other, "hook_event_name": "PostToolUse"}
        with mock.patch.object(registry, "get", lambda name: entry):
            result = guard.evaluate(payload, "codex", self.cfg, state_dir=self.state_dir, environ={})
        self.assertEqual(seen, [rollout])
        self.assertEqual(result.key, ids.session_key(rollout))
        self.assertEqual(guard._identity(payload, "codex"), rollout)
        self.assertEqual(guard._identity({"events_path": events, "transcript_path": other}, "copilot"), events)
        self.assertEqual(guard._identity({"copilot_events": copilot, "events_path": events}, "copilot"), copilot)

    def test_a_relative_path_names_no_session(self):
        self.say(120_000, sid="a")
        before = sorted(p.name for p in self.state_dir.iterdir())
        for harness, body in (("claude-code", {"transcript_path": "t.jsonl", "cwd": "/a/proj1"}),
                              ("codex", {"rollout_path": "rollout.jsonl", "cwd": "/a/proj1"}),
                              ("codex", {"rollout_path": "rollout.jsonl", "transcript_path": "/abs/t.jsonl"}),
                              ("copilot", {"events_path": "e.jsonl"}),
                              ("claude-code", {})):
            self.assertIsNone(guard._identity(body, harness))
            result = guard.evaluate(dict(body, hook_event_name="PostToolUse"), harness, self.cfg,
                                    state_dir=self.state_dir, environ={})
            self.assertNotIn("--state-dir", result.text or "")
        self.assertEqual(sorted(p.name for p in self.state_dir.iterdir()), before)
        self.assertIsNone(guard._identity({"transcript_path": "/a/t\0.jsonl"}, "claude-code"))

    def test_an_unknown_harness_takes_the_first_path_that_can_name_a_session(self):
        first, second = os.path.abspath("first.jsonl"), os.path.abspath("second.jsonl")
        self.assertEqual(guard._identity({"transcript_path": "rel.jsonl", "events_path": first}, "other"), first)
        self.assertEqual(guard._identity({"rollout_path": second, "events_path": first}, "other"), second)
        self.assertEqual(guard._identity({"copilot_events": first}, "other"), first)
        self.assertIsNone(guard._identity({"transcript_path": "rel.jsonl", "events_path": "e.jsonl"}, "other"))
        self.assertIsNone(guard._identity({"transcript_path": first + "\0"}, "other"))

    def test_a_drive_less_path_is_not_an_identity_on_windows(self):
        sep = chr(92)
        with_drive, no_drive = "D:" + sep + "rollout.jsonl", sep + "rollout.jsonl"
        with mock.patch.object(guard.os, "name", "nt"), \
                mock.patch.object(guard.os.path, "isabs", lambda p: p[:1] in (sep, "/") or p[1:2] == ":"), \
                mock.patch.object(guard.os.path, "splitdrive", lambda p: (p[:2], p[2:]) if p[1:2] == ":" else ("", p)):
            self.assertFalse(guard._can_name(no_drive))
            self.assertTrue(guard._can_name(with_drive))
            self.assertIsNone(guard._identity({"rollout_path": no_drive}, "codex"))
            self.assertEqual(guard._identity({"rollout_path": with_drive}, "codex"), with_drive)

    def test_a_nul_in_a_session_path_gives_no_warning_no_state_and_no_read(self):
        self.say(120_000, sid="a")
        before = sorted(p.name for p in self.state_dir.iterdir())
        good = os.path.abspath("good.jsonl")
        reads = []
        entry = registry.get("codex")._replace(read=lambda payload, environ: reads.append(payload))
        for body in ({"rollout_path": os.path.abspath("r") + "\0.jsonl"},
                     {"rollout_path": good, "transcript_path": os.path.abspath("t") + "\0"},
                     {"session_id": "sid-1", "events_path": "e\0.jsonl"}):
            with mock.patch.object(registry, "get", lambda name: entry):
                result = guard.evaluate(dict(body, hook_event_name="PostToolUse"), "codex", self.cfg,
                                        state_dir=self.state_dir, environ={})
            self.assertEqual((result.action, result.text), ("none", None))
        self.assertEqual(reads, [])
        self.assertEqual(sorted(p.name for p in self.state_dir.iterdir()), before)

    def test_a_nul_in_a_camel_case_path_spelling_is_caught_too(self):
        good = os.path.abspath("good.jsonl")
        reads = []
        entry = registry.get("codex")._replace(read=lambda payload, environ: reads.append(payload))
        for body in ({"rollout_path": good, "rolloutPath": os.path.abspath("r") + "\0.jsonl"},
                     {"transcript_path": good, "transcriptPath": os.path.abspath("t") + "\0.jsonl"},
                     {"rollout_path": good, "events_path": good, "copilot_events": good,
                      "rolloutPath": "r\0"}):
            with mock.patch.object(registry, "get", lambda name: entry):
                result = guard.evaluate(dict(body, hook_event_name="PostToolUse"), "codex", self.cfg,
                                        state_dir=self.state_dir, environ={})
            self.assertEqual((result.action, result.text), ("none", None))
        self.assertEqual(reads, [])

    def test_the_printed_command_changes_only_this_session(self):
        self.say(120_000, sid="a")
        key = ids.session_key("a")
        state.write_snooze(self.state_dir, key, off=True)
        self.assertEqual(self.say(300_000, sid="a").action, "none")
        self.assertEqual(self.say(300_000, sid="b").action, "warn")

    def test_extend_raises_this_sessions_limits(self):
        key = ids.session_key(SID)
        state.write_snooze(self.state_dir, key, extend=50_000)
        self.assertEqual([self.say(f).action for f in (120_000, 150_000)], ["none", "warn"])
        state.write_snooze(self.state_dir, key, clear=True)
        self.assertEqual(state.read_snooze(self.state_dir, key), {"off": False, "extend": 0})

    def test_extend_is_range_checked_and_the_key_is_hex(self):
        with self.assertRaises(ValueError):
            state.write_snooze(self.state_dir, ids.session_key("a"), extend=5)
        with self.assertRaises(ValueError):
            state.write_snooze(self.state_dir, "../../x", off=True)

    def test_a_damaged_state_file_is_an_empty_state(self):
        self.say(120_000)
        (self.state_dir / ("fillguard-%s.json" % ids.session_key(SID))).write_text("{not json", encoding="utf-8")
        self.assertEqual(self.say(121_000).action, "warn")

    def test_old_state_files_are_pruned_when_a_new_one_is_made(self):
        self.say(120_000, sid="old")
        old = self.state_dir / ("fillguard-%s.json" % ids.session_key("old"))
        os.utime(old, (1, 1))
        self.say(120_000, sid="new")
        self.assertFalse(old.exists())

    def test_without_any_folder_nothing_is_kept_and_nothing_fails(self):
        lines(self.transcript, [cases.claude(120_000)])
        body = {"hook_event_name": "PostToolUse", "session_id": SID, "transcript_path": str(self.transcript)}
        self.assertEqual(guard.evaluate(body, "claude-code").action, "warn")
        self.assertEqual(guard.evaluate(body, "claude-code").action, "warn")


class Settings(Base):
    def layers(self, **parts):
        return [config.parse_layer(data, name) for name, data in parts.items()]

    def test_the_documented_order_scope_by_scope(self):
        user = {"settings": {"warn_tokens": 90_000, "renotice_tokens": 30_000},
                "harnesses": {"codex": {"warn_tokens": 80_000}},
                "models": {"gpt-*": {"warn_tokens": 70_000}},
                "harness_models": {"codex": {"gpt-5": {"warn_tokens": 60_000}}}}
        project = {"settings": {"warn_tokens": 95_000}}
        layers = [config.parse_layer(user, "user file"), config.parse_layer(project, "project file")]
        resolved = lambda h, m: config.resolve(h, m, layers)["warn_tokens"]  # noqa: E731
        self.assertEqual(resolved("claude-code", None), 90_000)              # a higher project limit has no effect
        self.assertEqual(resolved("codex", None), 80_000)                    # harness over settings
        self.assertEqual(resolved("claude-code", "gpt-4"), 70_000)           # model over harness
        self.assertEqual(resolved("codex", "gpt-4"), 70_000)
        self.assertEqual(resolved("codex", "gpt-5"), 60_000)                 # harness+model over model
        self.assertEqual(config.resolve("codex", "gpt-5", layers)["renotice_tokens"], 30_000)

    def test_exact_beats_glob_and_longer_glob_beats_shorter(self):
        layer = config.parse_layer({"models": {"m-*": {"warn_tokens": 10_000}, "m-big-*": {"warn_tokens": 20_000},
                                               "m-big-1": {"warn_tokens": 30_000}}}, "user file")
        for model, want in (("m-small", 10_000), ("m-big-2", 20_000), ("m-big-1", 30_000)):
            self.assertEqual(config.resolve("x", model, [layer])["warn_tokens"], want)
        self.assertEqual(config.resolve("x", "other", [layer])["warn_tokens"], 100_000)
        self.assertEqual(config.resolve("x", None, [layer])["warn_tokens"], 100_000)

    def test_an_alias_names_a_model_or_a_glob(self):
        layer = config.parse_layer({"aliases": {"fast": "m-fast-*"}, "models": {"fast": {"warn_tokens": 15_000}}},
                                   "user file")
        self.assertEqual(config.resolve("x", "m-fast-2", [layer])["warn_tokens"], 15_000)
        self.assertEqual(config.resolve("x", "m-slow", [layer])["warn_tokens"], 100_000)

    def test_env_beats_files_and_the_session_beats_env(self):
        layer = config.parse_layer({"settings": {"warn_tokens": 90_000}}, "project file")
        env = {"FILLGUARD_WARN_TOKENS": "70000"}
        self.assertEqual(config.resolve("x", None, [layer], env)["warn_tokens"], 70_000)
        resolved = config.resolve("x", None, [layer], env, {"off": True, "extend": 5_000})
        self.assertEqual((resolved["warn_tokens"], resolved["enabled"]), (75_000, False))
        self.assertIn("env FILLGUARD_WARN_TOKENS", resolved.origins["warn_tokens"])
        self.assertIn("session", resolved.origins["enabled"])

    def test_every_value_says_where_it_came_from(self):
        layer = config.parse_layer({"harnesses": {"codex": {"warn_tokens": 80_000}}}, "project file")
        resolved = config.resolve("codex", None, [layer])
        self.assertEqual(resolved.origins["warn_tokens"], "project file: harnesses.codex")
        self.assertEqual(resolved.origins["renotice_tokens"], "built-in")

    def refused(self, data, *needles):
        with self.assertRaises(config.ConfigError) as caught:
            config.parse_layer(data, "user file", "/p/fillguard.json")
        for needle in needles:
            self.assertIn(needle, str(caught.exception))

    def test_refusals_name_the_scope_and_the_key(self):
        self.refused({"settings": {"warn_tokens": "100000"}}, "settings", "warn_tokens", "integer")
        self.refused({"models": {"m": {"warn_tokens": -5}}}, "models.m", "warn_tokens")
        self.refused({"harnesses": {"codex": {"warn_tokens": True}}}, "harnesses.codex", "warn_tokens")
        self.refused({"harnesses": {"codex": {"warn_tokens": 999}}}, "harnesses.codex", "1000")
        self.refused({"harness_models": {"codex": {"m": {"renotice_tokens": 1.5}}}}, "harness_models.codex.m")
        self.refused({"settings": {"warn_token": 1_000}}, "warn_token", "unknown")
        self.refused({"settings": {"warn_tokens": 200_000, "block_tokens": 150_000}}, "settings", "block_tokens")
        self.refused({"settings": {"block": True, "block_tokens": None}}, "block")
        self.refused({"settings": {"warn_text": "{figure} {nope}"}}, "warn_text", "{nope}")
        self.refused({"settings": {"warn_text": "{figure.__class__}"}}, "warn_text")
        self.refused({"settings": {"warn_text": "{figure!r}"}}, "warn_text")
        self.refused({"modelz": {}}, "modelz")
        self.refused({"harnesses": {"Bad Name": {}}}, "Bad Name")
        self.refused({"version": 2}, "version")
        self.refused([], "one JSON object")

    def test_a_pair_split_across_scopes_is_refused_at_resolution_naming_both_sources(self):
        layers = self.layers(**{"user file": {"settings": {"warn_tokens": 120_000},
                                               "models": {"m": {"block_tokens": 110_000}}}})
        self.assertEqual(config.resolve("x", "other", layers)["block_tokens"], None)
        with self.assertRaises(config.ConfigError) as caught:
            config.resolve("x", "m", layers)
        text = str(caught.exception)
        for part in ("warn_tokens=120000", "settings", "block_tokens=110000", "models.m"):
            self.assertIn(part, text)

    def test_files_that_cannot_load_are_refused_with_their_path(self):
        bad = self.tmp / "bad.json"
        bad.write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(config.ConfigError, "not valid JSON"):
            config.load_file(bad, "user file")
        bad.write_text('{"settings": {"warn_tokens": 5000, "warn_tokens": 6000}}', encoding="utf-8")
        with self.assertRaisesRegex(config.ConfigError, "appears twice"):
            config.load_file(bad, "user file")
        bad.write_text(" " * (config.MAX_FILE_BYTES + 1), encoding="utf-8")
        with self.assertRaisesRegex(config.ConfigError, "larger than"):
            config.load_file(bad, "user file")
        self.assertIsNone(config.load_file(self.tmp / "missing.json", "user file"))

    def test_the_lower_limit_of_the_two_files_counts(self):
        user = self.tmp / "user.json"
        user.write_text(json.dumps({"settings": {"warn_tokens": 40_000, "renotice_tokens": 5_000}}), encoding="utf-8")
        self.write_config({"settings": {"warn_tokens": 60_000}})
        for limit, want in ((60_000, 60_000), (80_000, 60_000)):
            user.write_text(json.dumps({"settings": {"warn_tokens": limit, "renotice_tokens": 5_000}}), encoding="utf-8")
            resolved = config.resolve("x", None, [config.load_file(user, "user file"), config.load_project(self.cfg)[0]])
            self.assertEqual((resolved["warn_tokens"], resolved["renotice_tokens"]), (want, 5_000))
        user.write_text(json.dumps({"settings": {"warn_tokens": 40_000}}), encoding="utf-8")
        lines(self.transcript, [cases.claude(50_000)])
        body = {"hook_event_name": "PostToolUse", "session_id": SID, "transcript_path": str(self.transcript)}
        self.assertEqual(guard.evaluate(body, "claude-code", self.tmp / "none", user_file=user).action, "warn")

    def test_bad_environment_values_are_refused_by_name(self):
        for env in ({"FILLGUARD_WARN_TOKENS": "lots"}, {"FILLGUARD_WARN_TOKENS": "5"},
                    {"FILLGUARD_OFF": "maybe"}, {"FILLGUARD_BLOCK_TOKENS": "-3"}):
            with self.assertRaises(config.ConfigError) as caught:
                config.env_overrides(env)
            self.assertIn("FILLGUARD_", str(caught.exception))
        self.assertEqual(config.env_overrides({"FILLGUARD_BLOCK_TOKENS": ""}), {})

    def test_copilot_is_a_scope_like_any_other(self):
        layer = config.parse_layer({"harnesses": {"copilot": {"warn_tokens": 50_000}}}, "project file")
        self.assertEqual(config.resolve("copilot", None, [layer])["warn_tokens"], 50_000)
        self.assertEqual(config.resolve("codex", None, [layer])["warn_tokens"], 100_000)


class Harnesses(Base):
    def tearDown(self):
        registry.unregister("fake")
        registry.unregister("fake-two")

    def test_a_third_reader_plugs_in_without_touching_the_core(self):
        calls = []

        def reader(payload, environ):
            calls.append(payload.get("session_id"))
            return measure.Reading(payload["fake_fill"], "Fake meter", model="fake-1")

        registry.register("fake", reader, label="Fake")
        user = self.write_config({"harnesses": {"fake": {"warn_tokens": 5_000}},
                                  "models": {"fake-*": {"renotice_tokens": 2_000}}}, "user.json")
        body = {"hook_event_name": "PostToolUse", "session_id": SID, "fake_fill": 6_000}
        first = guard.evaluate(body, "fake", self.cfg, state_dir=self.state_dir, user_file=user)
        self.assertEqual((first.action, first.model), ("warn", "fake-1"))
        self.assertIn("Fake meter", first.text)
        body["fake_fill"] = 8_000
        self.assertEqual(guard.evaluate(body, "fake", self.cfg, state_dir=self.state_dir, user_file=user).action, "warn")
        self.assertEqual(calls, [SID, SID])
        self.assertIn("fake", registry.names())

    def test_a_reader_with_no_figure_is_reported_never_silent(self):
        registry.register("fake", lambda p, e: measure.Reading(None, "none", measure.UNSUPPORTED,
                                                               note="it exposes no token figure"))
        body = {"hook_event_name": "PostToolUse", "session_id": SID}
        first = guard.evaluate(body, "fake", self.cfg, state_dir=self.state_dir)
        self.assertEqual(first.action, "blind")
        self.assertIn("no fill reading for fake", first.text)
        self.assertIn("it exposes no token figure", first.text)
        self.assertEqual(guard.evaluate(body, "fake", self.cfg, state_dir=self.state_dir).action, "none")

    def test_names_are_checked_and_not_taken_twice(self):
        registry.register("fake", lambda p, e: None, aliases=("fake-two",))
        with self.assertRaises(ValueError):
            registry.register("fake", lambda p, e: None)
        with self.assertRaises(ValueError):
            registry.register("fake-three", lambda p, e: None, aliases=("fake-two",))
        with self.assertRaises(ValueError):
            registry.register("Bad Name", lambda p, e: None)
        with self.assertRaises(TypeError):
            registry.register("fake-four", "not callable")
        self.assertEqual(registry.get("fake-two").name, "fake")
        registry.unregister("fake")
        with self.assertRaises(registry.UnknownHarness):
            registry.get("fake-two")

    def test_the_three_built_in_harnesses_and_the_claude_alias(self):
        self.assertEqual(registry.names()[:3], ["claude-code", "codex", "copilot"])
        self.assertEqual(registry.get("claude").name, "claude-code")
        self.assertTrue(registry.get("claude-code").can_block)
        self.assertTrue(registry.get("codex").can_block)
        self.assertFalse(registry.get("copilot").can_block)


class Responses(unittest.TestCase):
    def result(self, action, text="t", harness="claude-code"):
        return guard.Result(action, text, 1, "s", "k" * 16, harness)

    def test_forms(self):
        self.assertIsNone(respond.hook_output(self.result("none", None)))
        warn = respond.hook_output(self.result("warn"), "PostToolBatch")
        self.assertEqual(warn, {"hookSpecificOutput": {"hookEventName": "PostToolBatch", "additionalContext": "t"}})
        self.assertEqual(respond.hook_output(self.result("block")), {"decision": "block", "reason": "t"})
        both = respond.hook_output(self.result("warn", harness="copilot"), "PostToolUse")
        self.assertEqual(both["additionalContext"], "t")
        self.assertIn("hookSpecificOutput", both)
        self.assertNotIn("additionalContext", respond.hook_output(self.result("warn", harness="codex")))


class CommandLine(Base):
    def env(self):
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "PYTHONPATH", "VIRTUAL_ENV")}
        extra = [os.path.abspath(p) for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
        env["PYTHONPATH"] = os.pathsep.join([str(Path(guard.__file__).resolve().parent.parent)] + extra)
        env.update({"HOME": str(self.tmp), "PYTHONDONTWRITEBYTECODE": "1"})
        return env

    def run_cli(self, *args, stdin=None):
        return subprocess.run([sys.executable, "-m", PACKAGE, *args], input=stdin, capture_output=True,
                              text=True, env=self.env(), cwd=str(self.tmp), timeout=60)

    def hook(self, fill, harness="claude-code"):
        lines(self.transcript, [cases.claude(fill)])
        payload = json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": SID,
                              "transcript_path": str(self.transcript)})
        return self.run_cli("hook", "--harness", harness, "--config-dir", str(self.cfg),
                            "--state-dir", str(self.state_dir), stdin=payload)

    def test_hook_prints_a_response_only_when_there_is_something_to_say(self):
        self.assertEqual(self.hook(50_000).stdout, "")
        done = self.hook(120_000)
        self.assertEqual(done.returncode, 0)
        out = json.loads(done.stdout)
        self.assertIn("120,000", out["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertIn(PACKAGE, out["hookSpecificOutput"]["additionalContext"])

    def test_hook_never_fails_the_session(self):
        for stdin in ("", "not json", "[1]", '{"session_id": 5}'):
            done = self.run_cli("hook", "--harness", "claude-code", stdin=stdin)
            self.assertEqual(done.returncode, 0)
            self.assertEqual(done.stdout, "")
        unknown = self.run_cli("hook", "--harness", "nope", stdin="{}")
        self.assertEqual((unknown.returncode, unknown.stdout), (0, ""))
        self.assertIn("no harness named", unknown.stderr)

    def test_check_prints_the_figure_the_source_and_the_decision(self):
        rollout = lines(self.tmp / "r.jsonl", [cases.codex(112_400)])
        done = self.run_cli("check", "--harness", "codex", "--path", str(rollout))
        self.assertEqual(done.returncode, 0)
        for part in ("112,400", "Codex token_count", "status: ok", "warn"):
            self.assertIn(part, done.stdout)
        info = json.loads(self.run_cli("check", "--harness", "codex", "--path", str(rollout), "--json").stdout)
        self.assertEqual((info["figure"], info["block_active"]), (112_400, False))

    def test_check_says_when_there_is_no_figure(self):
        events = lines(self.tmp / "e.jsonl", [cases.copilot_noise() for _ in range(25)])
        done = self.run_cli("check", "--harness", "copilot", "--path", str(events))
        self.assertIn("no figure", done.stdout)
        self.assertIn("status: blind", done.stdout)

    def test_snooze_writes_the_session_file_and_refuses_a_bad_key(self):
        key = ids.session_key(SID)
        self.assertEqual(self.run_cli("snooze", "--key", key, "--state-dir", str(self.state_dir), "--off").returncode, 0)
        self.assertEqual(state.read_snooze(self.state_dir, key)["off"], True)
        self.assertEqual(self.hook(300_000).stdout, "")
        self.assertEqual(self.run_cli("snooze", "--key", "../../x", "--state-dir", str(self.state_dir), "--off").returncode, 2)
        self.assertEqual(self.run_cli("snooze", "--key", key, "--state-dir", str(self.state_dir), "--extend", "5").returncode, 2)

    def test_the_command_the_warning_prints_works_as_printed(self):
        text = json.loads(self.hook(120_000).stdout)["hookSpecificOutput"]["additionalContext"]
        command = text.split("Silence for this session: ", 1)[1]
        done = subprocess.run(shlex.split(command), capture_output=True, text=True, cwd=str(self.tmp), timeout=60,
                              env=self.env())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(state.read_snooze(self.state_dir, ids.session_key(SID))["off"], True)

    def test_config_shows_the_resolved_values_and_where_each_came_from(self):
        self.write_config({"harnesses": {"codex": {"warn_tokens": 80_000}}})
        user = self.write_config({"models": {"gpt-*": {"renotice_tokens": 12_000}}}, "user.json")
        done = self.run_cli("config", "--harness", "codex", "--model", "gpt-5", "--config-dir", str(self.cfg),
                            "--user-config", str(user))
        self.assertEqual(done.returncode, 0, done.stderr)
        rows = {line.split()[0]: line for line in done.stdout.splitlines()[2:]}
        self.assertIn("80000", rows["warn_tokens"])
        self.assertIn("project file: harnesses.codex", rows["warn_tokens"])
        self.assertIn("user file: models.gpt-*", rows["renotice_tokens"])
        self.assertIn("built-in", rows["reset_margin_tokens"])
        data = json.loads(self.run_cli("config", "--harness", "codex", "--model", "gpt-5", "--config-dir",
                                       str(self.cfg), "--json").stdout)
        self.assertEqual(data["settings"]["warn_tokens"], {"value": 80_000, "from": "project file: harnesses.codex"})

    def test_config_validate_finds_a_bad_pair_that_the_current_model_does_not_hit(self):
        user = self.write_config({"settings": {"warn_tokens": 120_000}, "models": {"m": {"block_tokens": 110_000}}}, "user.json")
        plain = self.run_cli("config", "--harness", "codex", "--user-config", str(user))
        self.assertEqual(plain.returncode, 0)
        checked = self.run_cli("config", "--harness", "codex", "--user-config", str(user), "--validate")
        self.assertEqual(checked.returncode, 2)
        self.assertIn("models.m", checked.stderr)

    def test_config_refuses_a_bad_file_with_a_named_error(self):
        self.write_config({"harnesses": {"codex": {"warn_tokens": "high"}}})
        done = self.run_cli("config", "--harness", "codex", "--config-dir", str(self.cfg))
        self.assertEqual(done.returncode, 2)
        self.assertIn("harnesses.codex", done.stderr)
        self.assertIn("warn_tokens", done.stderr)

    def test_harnesses_lists_what_is_registered(self):
        done = self.run_cli("harnesses")
        self.assertEqual(done.stdout.split(), ["claude-code", "(can", "block)", "codex", "(can", "block)", "copilot"])


if __name__ == "__main__":
    unittest.main()
