import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import errno
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ["quick-lane", "correct", "handover", "spar", "split", "conduct", "integrate", "arbiter", "budget", "oversee", "walkthrough", "move", "kumite"]
AGENTS = ["implementer", "reviewer", "researcher"]
CODEX_TOP = "harnesses/codex/composed/"
CODEX_SKILLS = sorted([".agents/skills/%s/SKILL.md" % s for s in SKILLS] + [".agents/kumite/agents/%s.md" % a for a in AGENTS]
                      + [".agents/kumite/lead.md"])
CLAUDE = sorted([".claude/agents/%s.md" % a for a in AGENTS] + [".claude/skills/%s/SKILL.md" % s for s in SKILLS])


def copilot():
    guard = sorted(p.name for p in (ROOT / "guard").glob("*.py"))
    return sorted([".github/agents/%s.agent.md" % a for a in AGENTS] + [".github/skills/%s/SKILL.md" % s for s in SKILLS]
                  + [".github/copilot-instructions.md", ".github/hooks/kumite-guard.json", ".github/kumite/hooks/guard_hook.py"]
                  + [".github/kumite/guard/" + n for n in guard])


def codex():
    guard = sorted(p.name for p in (ROOT / "guard").glob("*.py"))
    return sorted(["hooks.json", "kumite/hooks/guard_hook.py"] + ["kumite/guard/" + n for n in guard])


def run(*args):
    return subprocess.run([sys.executable] + list(args), cwd=str(ROOT), capture_output=True, text=True)


def files(folder, but=None):
    """Every regular file. What cannot be read is an error, and a link or a special file an AssertionError; only the path `but` is left out."""
    found, todo = [], [Path(folder)]
    while todo:
        with os.scandir(str(todo.pop())) as entries:
            for entry in entries:
                rel, mode = Path(entry.path).relative_to(folder).as_posix(), entry.stat(follow_symlinks=False).st_mode
                if rel == but:
                    continue
                if stat.S_ISDIR(mode):
                    todo.append(Path(entry.path))
                elif stat.S_ISREG(mode):
                    found.append(rel)
                else:
                    raise AssertionError("%s is not a regular file or a folder" % entry.path)
    return sorted(found)


def agents_in(text, known):
    """The known agent names that stand in the text as whole names: `researcher-old` and `reviewer.md` are not agents.
    A name is the whole text between two backticks; with no backticks, a whole word split on spaces and commas."""
    words = set(re.findall(r"`([^`]+)`", text) or [w for w in re.split(r"[\s,]+", text) if w])
    return [name for name in known if name in words]


def said_in(line, known):
    """The agent names in the list of one line: the first cell of a table row, else the text up to the first `)`."""
    return agents_in(line.split("|")[1] if line.startswith("|") else line.split(")")[0], known)


def agent_lists():
    """Every place that lists the agents, with the names it holds."""
    sys.path.insert(0, str(ROOT))
    import install
    from kumite_models import reader

    def load(rel):
        return json.loads((ROOT / rel).read_text(encoding="utf-8"))

    def names(rel, suffix):
        return sorted(p.name[:-len(suffix)] for p in (ROOT / rel).glob("*" + suffix))

    def said(rel, start):
        line, = [ln for ln in (ROOT / rel).read_text(encoding="utf-8").splitlines() if ln.startswith(start)]
        return said_in(line, names("kit/agents", ".md"))

    return {
        "AGENTS.md": said("AGENTS.md", "| Change the implementer"),
        "copilot instructions.md": said("harnesses/copilot/instructions.md", "- Agents are in"),
        "kit/agents": names("kit/agents", ".md"),
        "install.py": sorted(install.AGENTS),
        "claude-code frontmatter.json": sorted(load("harnesses/claude-code/frontmatter.json")["agents"]),
        "copilot frontmatter.json": sorted(load("harnesses/copilot/frontmatter.json")["agents"]),
        "codex frontmatter.json": sorted(load("harnesses/codex/frontmatter.json")["agents"]),
        ".claude-plugin/plugin.json": sorted(Path(a).stem for a in load(".claude-plugin/plugin.json")["agents"]),
        "claude-code composed": names("harnesses/claude-code/composed/agents", ".md"),
        "copilot composed": names("harnesses/copilot/composed/.github/agents", ".agent.md"),
        "codex composed": names(CODEX_TOP + ".agents/kumite/agents", ".md"),
        "models.default.json roles": sorted(set(load("kit/models.default.json")["roles"]) - {"lead"}),
        "kumite_models ROLES": sorted(set(reader.ROLES) - {"lead"}),
    }


def lists_that_lack(lists):
    """For each list, the agents that another list has and it lacks."""
    every = set().union(*(set(got) for got in lists.values()))
    return {where: sorted(every - set(got)) for where, got in lists.items() if every - set(got)}


class ComposeTests(unittest.TestCase):
    def test_frontmatter_values_are_plain_scalars(self):
        import json
        for h in ("claude-code", "copilot", "codex"):
            data = json.loads((ROOT / "harnesses" / h / "frontmatter.json").read_text(encoding="utf-8"))
            for kind in data.values():
                for entry in kind.values():
                    for key, value in entry.items():
                        self.assertNotIn(": ", value, "%s %s" % (h, key))
                        self.assertNotIn(" #", value, "%s %s" % (h, key))

    def test_harness_doc_lists_the_installed_skills(self):
        doc = (ROOT / "docs" / "harnesses.md").read_text(encoding="utf-8")
        listing = "%d skills (%s)" % (len(SKILLS), ", ".join("`%s`" % s for s in SKILLS))
        self.assertIn(listing, doc)

    def test_fresh_composition_equals_committed(self):
        r = run("tools/build_harness.py", "--check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_composed_handover_and_conduct_hold_the_kit_location(self):
        for rel in ("harnesses/claude-code/composed/skills/handover/SKILL.md",
                    "harnesses/copilot/composed/.github/skills/handover/SKILL.md",
                    "harnesses/claude-code/composed/skills/conduct/SKILL.md",
                    "harnesses/copilot/composed/.github/skills/conduct/SKILL.md",
                    CODEX_TOP + ".agents/skills/handover/SKILL.md", CODEX_TOP + ".agents/skills/conduct/SKILL.md"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("Kit location.", text, rel)
            self.assertIn("plugin.json", text, rel)

    def test_composed_kumite_holds_the_kit_location(self):
        for rel in ("harnesses/claude-code/composed/skills/kumite/SKILL.md",
                    "harnesses/copilot/composed/.github/skills/kumite/SKILL.md",
                    CODEX_TOP + ".agents/skills/kumite/SKILL.md"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            run, = [ln for ln in text.splitlines() if ln.startswith("6. **Run**")]
            self.assertIn("before you use its answer, read `<kit>/docs/rare-cases.md`, part 2.", run, rel)
            self.assertIn("Kit location.", text, rel)

    def test_the_part_that_step_6_names_holds_the_command_of_the_check(self):
        page = (ROOT / "docs" / "rare-cases.md").read_text(encoding="utf-8")
        self.assertIn("python3 <kit>/tools/research_check.py --answer <file>", page.split("\n## Part 2: ")[1].split("\n## ")[0])

    def test_every_skill_file_of_the_kit_is_in_each_harness_and_in_the_installer(self):
        # Wrong version: a new kit/skills/<name>.md that no harness composes or installs, while other skills already point to it.
        kit = sorted(name[:-3] for name in os.listdir(str(ROOT / "kit" / "skills")) if name.endswith(".md"))
        lists = {h: json.loads((ROOT / "harnesses" / h / "frontmatter.json").read_text(encoding="utf-8"))["skills"] for h in ("claude-code", "copilot", "codex")}
        lists["install.py"] = re.findall(r'"([^"]+)"', re.search(r"^SKILLS = \[(.*)\]$", (ROOT / "install.py").read_text(encoding="utf-8"), re.M).group(1))
        for where, names in lists.items():
            with self.subTest(where=where):
                self.assertEqual(sorted(names), kit)

    def test_frontmatter_lists_every_skill_and_route_names_arbiter_and_budget(self):
        for h in ("claude-code", "copilot", "codex"):
            data = json.loads((ROOT / "harnesses" / h / "frontmatter.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(data["skills"]), sorted(SKILLS), h)
        text = (ROOT / "kit" / "skills" / "kumite.md").read_text(encoding="utf-8")
        route = text.split("## The route")[1].split("\n## ")[0]
        lines = route.strip().splitlines()
        table = []
        for l in lines[lines.index(next(x for x in lines if x.startswith("|"))):]:
            if not l.startswith("|"):
                break
            table.append(l)
        rows = [l.split("|") for l in table if not l.startswith("|---")]
        named = set()
        for cells in rows[1:]:
            named.update(re.findall(r"`([^`]+)`", cells[2]))
        for name in ("arbiter.md", "budget.md"):
            self.assertIn(name, named)

    def test_reviewer_has_no_write_tool(self):
        text = (ROOT / "harnesses/claude-code/composed/agents/reviewer.md").read_text(encoding="utf-8")
        front = text.split("---\n")[1]
        tools = [l for l in front.splitlines() if l.startswith("tools:")]
        self.assertEqual(len(tools), 1)
        self.assertIsNone(re.search(r"\b(Edit|Write|MultiEdit)\b", tools[0]))


class AgentListTests(unittest.TestCase):
    def test_no_list_lacks_an_agent_that_another_has(self):
        lists = agent_lists()
        self.assertEqual(lists_that_lack(lists), {})
        self.assertIn("researcher", lists["kit/agents"])
        for where in lists:      # wrong version: any one of the lists without the researcher
            wrong = dict(lists, **{where: [name for name in lists[where] if name != "researcher"]})
            self.assertEqual(lists_that_lack(wrong), {where: ["researcher"]})

    def test_an_agent_name_is_read_as_a_whole_name(self):
        # Wrong version: `researcher-old` in harnesses/copilot/instructions.md counted as `researcher`.
        known = ["implementer", "researcher", "reviewer"]
        self.assertEqual(agents_in("(`implementer`, `researcher-old`, `reviewer`", known), ["implementer", "reviewer"])
        self.assertEqual(agents_in("(`implementer`, `researcher`, `reviewer`", known), known)
        self.assertEqual(agents_in("Change the implementer, reviewer or researcher agent", known), known)
        text = (ROOT / "harnesses/copilot/instructions.md").read_text(encoding="utf-8")
        self.assertIn("`researcher`", text)
        self.assertEqual(agent_lists()["copilot instructions.md"], known)

    def test_a_wrong_name_in_the_real_lists_is_not_counted(self):
        # Wrong versions: `reviewer.md` or `researcher-old` in the place of the right name, in both files.
        known = ["implementer", "researcher", "reviewer"]
        for rel, start in (("AGENTS.md", "| Change the implementer"), ("harnesses/copilot/instructions.md", "- Agents are in")):
            line, = [ln for ln in (ROOT / rel).read_text(encoding="utf-8").splitlines() if ln.startswith(start)]
            self.assertEqual(said_in(line, known), known, rel)
            for name, wrong in (("reviewer", "reviewer.md"), ("researcher", "researcher-old")):
                part = line if line.startswith("|") else line.split(")")[0]
                bad = re.sub(r"(?<![\w-])%s(?![\w-])" % name, wrong, part, count=1)
                self.assertNotEqual(bad, part, rel)
                self.assertEqual(said_in(bad, known), [k for k in known if k != name], (rel, wrong))

    def test_researcher_front_matter_names_only_web_tools_and_the_owners_word(self):
        # It shows what the file asks for, not that a harness enforces it: kumite.md step 6 settles that before a start.
        for rel, want in (("harnesses/claude-code/composed/agents/researcher.md", "tools: WebFetch, WebSearch"),
                          ("harnesses/copilot/composed/.github/agents/researcher.agent.md", "tools: web")):
            front = (ROOT / rel).read_text(encoding="utf-8").split("---\n")[1]
            self.assertEqual([l for l in front.splitlines() if l.startswith("tools:")], [want], rel)
            self.assertIn("only for a kumite lead whose brief quotes the owner's recorded word for public web reads", front, rel)


def set_version(kit, version):
    """Write the version into the manifest of a kit copy."""
    path = Path(kit) / ".claude-plugin" / "plugin.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["version"] = version
    path.write_text(json.dumps(data), encoding="utf-8")


def copy_kit(folder, version):
    """A kit folder with the parts that the composer reads, its manifest set to the version."""
    for name in ("kit", "harnesses", ".claude-plugin"):
        shutil.copytree(str(ROOT / name), str(Path(folder) / name))
    (Path(folder) / "tools").mkdir()
    shutil.copy(str(ROOT / "tools" / "build_harness.py"), str(Path(folder) / "tools"))
    set_version(folder, version)
    return Path(folder)


TIMED_OUT = []       # filled by a build that timed out, emptied before each test


def build(kit, *args):
    """One run of the build tool of a kit copy. After a run that timed out, the later ones of the same test fail at once,
    so that a tool that blocks costs one wait and not one for each subtest."""
    if TIMED_OUT:
        raise AssertionError("not run: an earlier build of this test timed out")
    try:
        return subprocess.run([sys.executable, str(Path(kit) / "tools" / "build_harness.py")] + list(args),
                              cwd=str(kit), capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        TIMED_OUT.append(True)
        raise


def markdown(folder):
    return [Path(folder) / rel for rel in files(folder) if rel.endswith(".md")]


def snapshot(kit, but=None):
    """{path: (content, modification time)} of every file except the path `but`."""
    return {rel: ((Path(kit) / rel).read_bytes(), (Path(kit) / rel).stat().st_mtime_ns) for rel in files(kit, but)}


def composed(kit):
    """(path, kind, name) of every composed skill and agent."""
    claude, copilot_dir = Path(kit) / "harnesses/claude-code/composed", Path(kit) / "harnesses/copilot/composed/.github"
    return ([(base / "skills" / s / "SKILL.md", "skills", s) for base in (claude, copilot_dir) for s in SKILLS]
            + [(claude / "agents" / (a + ".md"), "agents", a) for a in AGENTS]
            + [(copilot_dir / "agents" / (a + ".agent.md"), "agents", a) for a in AGENTS]
            + [(Path(kit) / CODEX_TOP / ".agents/skills" / s / "SKILL.md", "skills", s) for s in SKILLS]
            + [(Path(kit) / CODEX_TOP / ".agents/kumite/agents" / (a + ".md"), "agents", a) for a in AGENTS])


class LoadedKitLineTests(unittest.TestCase):
    """The line `Loaded kit: <version>` in the composed files."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        TIMED_OUT.clear()

    def check_lines(self, kit, version):
        line = "Loaded kit: " + version
        for path, kind, name in composed(kit):
            text = path.read_text(encoding="utf-8")
            want = line if kind == "skills" else '%s. Put "%s" first in your answer, on its own line.' % (line, line)
            body = text.split("\n---\n", 1)[1]
            source = (Path(kit) / "kit" / kind / (name + ".md")).read_text(encoding="utf-8")
            self.assertTrue(body.startswith("\n" + want + "\n\n" + source.rstrip("\n")), path)
            self.assertEqual([ln for ln in text.splitlines() if ln.startswith("Loaded kit:")], [want], path)

    def test_every_composed_skill_and_agent_starts_with_the_line_of_the_manifest_version(self):
        manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(p for folder in ("claude-code/composed/skills", "claude-code/composed/agents", "copilot/composed/.github/skills",
                                                 "copilot/composed/.github/agents", "codex/composed/.agents/skills",
                                                 "codex/composed/.agents/kumite/agents")
                                for p in markdown(ROOT / "harnesses" / folder)), sorted(p for p, _, _ in composed(ROOT)))
        self.check_lines(ROOT, manifest["version"])

    def test_the_neutral_kit_files_hold_no_version_line(self):
        # Wrong version: the line written into kit/, where a harness that reads kit/ directly would keep an old one.
        for path in markdown(ROOT / "kit"):
            self.assertIsNone(re.search(r"(?m)^Loaded kit:|Loaded kit: [0-9]", path.read_text(encoding="utf-8")), path)

    def test_a_bumped_manifest_with_old_composed_files_fails_the_check(self):
        kit = copy_kit(self.tmp / "kit", "3.2.1")
        self.assertEqual(build(kit).returncode, 0)
        self.assertEqual(build(kit, "--check").returncode, 0)
        set_version(kit, "3.2.2")
        before = snapshot(kit)
        r = build(kit, "--check")
        self.assertEqual(snapshot(kit), before)            # the check writes nothing
        self.assertEqual((r.returncode, r.stderr), (1, ""))
        self.assertEqual(sorted(r.stdout.splitlines()),
                         sorted(["differs or missing: " + p.relative_to(kit).as_posix() for p, _, _ in composed(kit)]
                                + ["differs or missing: " + CODEX_TOP + ".agents/kumite/lead.md"]))
        self.assertEqual(build(kit).returncode, 0)
        self.check_lines(kit, "3.2.2")

    def test_one_stale_or_missing_composed_file_fails_the_check(self):
        # Wrong version: a check that lets a single bad file pass.
        kit = copy_kit(self.tmp / "kit", "3.2.1")
        self.assertEqual(build(kit).returncode, 0)
        path = kit / "harnesses/claude-code/composed/skills/spar/SKILL.md"
        text = path.read_text(encoding="utf-8")
        want = (1, "differs or missing: harnesses/claude-code/composed/skills/spar/SKILL.md\n", "")
        path.write_text(text.replace("Loaded kit: 3.2.1\n", "Loaded kit: 3.2.0\n"), encoding="utf-8")
        r = build(kit, "--check")
        self.assertEqual((r.returncode, r.stdout, r.stderr), want)
        path.unlink()
        r = build(kit, "--check")
        self.assertEqual((r.returncode, r.stdout, r.stderr), want)

    def test_a_build_with_no_composed_folders_writes_them_and_nothing_else(self):
        # Wrong versions: a writer that skips a file that is not there yet; a build that adds or changes a file under kit/,
        # also in a folder named composed there.
        kit = copy_kit(self.tmp / "kit", "3.2.1")
        for harness in ("claude-code", "copilot", "codex"):
            shutil.rmtree(str(kit / "harnesses" / harness / "composed"))
        before = snapshot(kit)
        self.assertEqual(build(kit).returncode, 0)
        self.check_lines(kit, "3.2.1")
        after = snapshot(kit)
        made = [p.relative_to(kit).as_posix() for p, _, _ in composed(kit)]
        made += ["harnesses/copilot/composed/.github/" + name for name in ("copilot-instructions.md", "hooks/kumite-guard.json")]
        made.append(CODEX_TOP + ".agents/kumite/lead.md")
        self.assertEqual(sorted(set(after) - set(before)), sorted(made))
        self.assertEqual({rel: after.get(rel) for rel in before}, before)
        self.assertEqual(build(kit, "--check").returncode, 0)

    SOURCES = (".claude-plugin/plugin.json", "harnesses/claude-code/kit-location.md", "harnesses/copilot/kit-location.md",
               "harnesses/copilot/frontmatter.json", "kit/skills/spar.md", "kit/agents/reviewer.md",
               "harnesses/copilot/hooks.json", "harnesses/copilot/instructions.md",
               "harnesses/codex/frontmatter.json", "harnesses/codex/kit-location.md", "harnesses/codex/lead.md")
    COMPOSED = "harnesses/claude-code/composed/skills/spar/SKILL.md"

    def refused(self, put):
        """With `put(path)` in the place of each file the tool reads or writes, one build and one check refuse and change nothing."""
        kit = copy_kit(self.tmp / "kit", "3.2.1")
        self.assertEqual(build(kit).returncode, 0)
        set_version(kit, "3.2.2")               # so a build that writes before it refuses changes the composed files
        for rel in self.SOURCES + (self.COMPOSED,):
            path, away = kit / rel, self.tmp / "away"
            path.rename(away)
            put(path)
            for args in ((), ("--check",)):
                with self.subTest(file=rel, args=args):
                    before, odd = snapshot(kit, but=rel), os.lstat(str(path))
                    r = build(kit, *args)
                    self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", rel + ": cannot read (not a regular file)\n"))
                    self.assertEqual(snapshot(kit, but=rel), before)
                    now = os.lstat(str(path))
                    self.assertEqual((now.st_mode, now.st_ino, now.st_mtime_ns), (odd.st_mode, odd.st_ino, odd.st_mtime_ns))
            path.rmdir() if stat.S_ISDIR(os.lstat(str(path)).st_mode) else path.unlink()
            away.rename(path)
        self.assertEqual((build(kit).returncode, build(kit, "--check").returncode), (0, 0))

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "symlink"), "no symbolic link on this system")
    def test_a_link_to_nothing_is_refused_and_not_taken_as_a_missing_file(self):
        # Wrong version: such a kit-location.md taken as "no note"; a build that writes through such a composed file.
        self.refused(lambda path: path.symlink_to("absent.md"))

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "symlink"), "no symbolic link on this system")
    def test_a_link_to_a_regular_file_is_refused(self):
        # Wrong version: a build that writes through the link into a file that is not its own.
        (self.tmp / "other.md").write_text("other", encoding="utf-8")
        self.refused(lambda path: path.symlink_to(self.tmp / "other.md"))
        self.assertEqual((self.tmp / "other.md").read_text(encoding="utf-8"), "other")

    def test_a_folder_in_the_place_of_a_file_is_refused(self):
        self.refused(lambda path: path.mkdir())

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no FIFO on this system")
    def test_a_pipe_is_refused_and_does_not_block(self):
        # Wrong version: a read or a write that waits for the other end of the pipe.
        self.refused(lambda path: os.mkfifo(str(path)))

    def test_a_build_that_blocks_costs_one_wait_per_test(self):
        # Wrong version: a timeout inside a subtest, after which the loop waits again for each of the other cases.
        real = subprocess.run
        for name in ("test_a_folder_in_the_place_of_a_file_is_refused", "test_a_version_with_a_suffix_is_taken",
                     "test_a_composed_path_below_a_regular_file_is_refused_and_not_missing",
                     "test_a_manifest_with_no_usable_version_is_exit_2_with_one_line_and_nothing_is_written"):
            runs, result = [], unittest.TestResult()

            def blocks_after_the_first(*args, **kw):
                runs.append(args)
                if len(runs) == 1:
                    return real(*args, **kw)
                raise subprocess.TimeoutExpired(args[0], kw["timeout"])

            with self.subTest(test=name):
                with mock.patch("subprocess.run", blocks_after_the_first):
                    type(self)(name).run(result)
                self.assertEqual((len(runs), result.wasSuccessful()), (2, False))

    def test_the_tests_with_a_link_or_a_pipe_run_on_a_system_without_them(self):
        # Wrong version: a fixture that calls os.mkfifo or os.symlink where the system has none, an error before any assertion.
        code = ("import os, sys, unittest\n"
                "for name in ('mkfifo', 'symlink'):\n"
                "    if hasattr(os, name):\n"
                "        delattr(os, name)\n"
                "unittest.main(module=None, argv=['tests'] + sys.argv[1:])\n")
        here = "tests.test_compose.LoadedKitLineTests."
        r = run("-c", code, here + "test_a_link_to_nothing_is_refused_and_not_taken_as_a_missing_file",
                here + "test_a_link_to_a_regular_file_is_refused", here + "test_a_pipe_is_refused_and_does_not_block",
                here + "test_the_file_list_fails_on_what_it_cannot_read",
                "tests.test_models.ModelsTest.test_a_manifest_that_is_a_pipe_is_unknown_and_does_not_block")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("OK (skipped=4)", r.stderr)

    def test_a_composed_path_below_a_regular_file_is_refused_and_not_missing(self):
        # Wrong version: only "not there" is absence; here the path cannot be looked at.
        kit = copy_kit(self.tmp / "kit", "3.2.1")
        self.assertEqual(build(kit).returncode, 0)
        set_version(kit, "3.2.2")
        folder = (kit / self.COMPOSED).parent
        shutil.rmtree(str(folder))
        folder.write_text("a file", encoding="utf-8")
        before = snapshot(kit)
        for args in ((), ("--check",)):
            with self.subTest(args=args):
                r = build(kit, *args)
                self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", self.COMPOSED + ": cannot read (NotADirectoryError)\n"))
                self.assertEqual(snapshot(kit), before)

    def test_the_file_list_fails_on_what_it_cannot_read(self):
        # Wrong version: a list that leaves the path out, so that two snapshots are equal and nobody looked at it.
        (self.tmp / "sub").mkdir()
        (self.tmp / "sub" / "a.md").write_text("a", encoding="utf-8")
        self.assertEqual(files(self.tmp), ["sub/a.md"])
        with self.assertRaises(OSError):
            files(self.tmp / "absent")              # a folder that cannot be listed
        odd = self.tmp / "sub" / "odd"
        puts = []
        if os.name != "nt" and hasattr(os, "symlink"):
            puts += [lambda: odd.symlink_to("odd"), lambda: odd.symlink_to("a.md")]
        if hasattr(os, "mkfifo"):
            puts.append(lambda: os.mkfifo(str(odd)))
        for put in puts:
            put()
            for look in (files, snapshot):
                with self.assertRaises(AssertionError):
                    look(self.tmp)
            odd.unlink()

    def test_the_file_list_fails_when_it_cannot_tell_a_folder_from_a_file(self):
        # Wrong version: os.walk, which takes such an entry as a file, so that nobody looks below the folder.
        class Listing(list):
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def __next__(self):
                if not self:
                    raise StopIteration
                return self.pop(0)

        (self.tmp / "sub").mkdir()
        entry = mock.Mock(path=str(self.tmp / "sub"))
        entry.name = "sub"
        for call in (entry.is_dir, entry.is_file, entry.is_symlink, entry.stat):
            call.side_effect = PermissionError("no")
        for look in (files, snapshot):
            with mock.patch("os.scandir", return_value=Listing([entry])), self.assertRaises(PermissionError):
                look(self.tmp)

    def test_a_version_with_a_suffix_is_taken(self):
        kit = copy_kit(self.tmp / "kit", "3.2.1")
        for version in ("3.2.1-rc.1", "3.2.1rc1", "3.2.1.dev1", "10.20.30+local"):
            with self.subTest(version=version):
                set_version(kit, version)
                self.assertEqual(build(kit).returncode, 0)
                self.check_lines(kit, version)

    def test_a_manifest_with_no_usable_version_is_exit_2_with_one_line_and_nothing_is_written(self):
        kit = copy_kit(self.tmp / "kit", "3.2.1")
        manifest = kit / ".claude-plugin" / "plugin.json"
        self.assertEqual(build(kit).returncode, 0)         # an already built tree: a refusal must not touch it
        cases = [("bad JSON", b"{not json"), ("not UTF-8", b"\xff\xfe\x80{"), ("a list", b'["3.2.1"]'), ("no version", b"{}")]
        cases += [(repr(v), json.dumps({"version": v}).encode()) for v in (None, 3, "", "3.2", "v3.2.1", "3.2.1" + ".4", "3.2.1\n", "3.2.1-")]
        for name, content in cases + [("missing", None)]:
            for args in ((), ("--check",)):
                with self.subTest(manifest=name, args=args):
                    if content is not None:
                        manifest.write_bytes(content)
                    elif manifest.exists():
                        manifest.unlink()
                    before = snapshot(kit)
                    r = build(kit, *args)
                    self.assertEqual((r.returncode, r.stdout), (2, ""), r.stderr)
                    self.assertEqual(len(r.stderr.splitlines()), 1, r.stderr)
                    self.assertTrue(r.stderr.startswith(".claude-plugin/plugin.json: "), r.stderr)
                    self.assertEqual(snapshot(kit), before)

    def test_a_session_folder_keeps_its_version_beside_a_newer_installed_kit(self):
        # The case of the issue, on generic copies: the session registered 0.1.3, the installed kit is 0.1.8.
        session, installed = copy_kit(self.tmp / "0.1.3", "0.1.3"), copy_kit(self.tmp / "0.1.8", "0.1.8")
        self.assertEqual((build(session).returncode, build(installed).returncode), (0, 0))
        skill = "harnesses/claude-code/composed/skills/quick-lane/SKILL.md"
        self.assertIn("\n---\n\nLoaded kit: 0.1.3\n\n# ", (session / skill).read_text(encoding="utf-8"))
        self.assertIn("\n---\n\nLoaded kit: 0.1.8\n\n# ", (installed / skill).read_text(encoding="utf-8"))
        self.check_lines(session, "0.1.3")


class CodexLeadTests(unittest.TestCase):
    """Codex as the lead: `install.py --harness codex --skills`, and the commands that `lead.md` gives."""

    SKILL = ".agents/skills/kumite/SKILL.md"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.project = self.tmp / "project"
        self.project.mkdir()

    def install(self, *args, target=None):
        return run("install.py", "--harness", "codex", "--skills", "--target", str(target or self.project), *args)

    def refused(self, r, words):
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(words, r.stderr)
        self.assertNotIn("wrote ", r.stdout)

    def test_the_dry_run_lists_the_files_and_apply_writes_the_composed_bytes(self):
        r = self.install()
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertEqual([l for l in r.stdout.splitlines() if l.startswith("would write ")], ["would write " + p for p in CODEX_SKILLS])
        self.assertEqual(files(self.project), [])
        self.assertNotIn("To start:", r.stdout)
        r = self.install("--apply")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertEqual({p: (self.project / p).read_bytes() for p in files(self.project)},
                         {p: (ROOT / CODEX_TOP / p).read_bytes() for p in CODEX_SKILLS})
        self.assertIn("To start: run `codex` in %s" % os.path.realpath(str(self.project)), r.stdout)
        self.assertIn("use kumite", r.stdout)
        self.assertNotIn("hook", r.stdout)                  # the guard is another install

    def test_a_target_that_is_missing_or_no_folder_is_refused_and_nothing_is_made(self):
        (self.tmp / "file").write_text("x", encoding="utf-8")
        for name in ("absent", "file"):
            for args in ((), ("--apply",), ("--apply", "--force")):
                with self.subTest(target=name, args=args):
                    self.refused(self.install(*args, target=self.tmp / name), "is not a folder that exists")
        self.assertEqual(files(self.tmp), ["file"])
        self.assertFalse((self.tmp / "absent").exists())

    def test_a_second_run_is_refused_without_force_and_changes_nothing_with_it(self):
        self.assertEqual(self.install("--apply").returncode, 0)
        before = snapshot(self.project)
        self.assertNotIn("stands there", self.install().stdout)
        self.refused(self.install("--apply"), "refusing to overwrite")
        r = self.install("--apply", "--force")
        self.assertEqual((r.returncode, r.stdout.count("unchanged "), r.stdout.count("wrote ")), (0, len(CODEX_SKILLS), 0))
        self.assertEqual(snapshot(self.project), before)

    def test_a_file_that_differs_is_marked_then_refused_then_saved_by_force(self):
        # A file of the person and a changed file of the kit are not told apart.
        mine, backup = self.project / self.SKILL, self.project / (self.SKILL + ".kumite-bak")
        mine.parent.mkdir(parents=True)
        mine.write_text("mine\n", encoding="utf-8")
        self.assertIn("would write %s (a different file stands there)" % self.SKILL, self.install().stdout.splitlines())
        self.refused(self.install("--apply"), "refusing to overwrite " + self.SKILL)
        self.assertEqual(files(self.project), [self.SKILL])
        self.assertEqual(self.install("--apply", "--force").returncode, 0)
        self.assertEqual(backup.read_text(encoding="utf-8"), "mine\n")
        # the file holds the kit's text: a backup with other bytes is no reason to refuse
        self.assertEqual(self.install("--apply", "--force").returncode, 0)
        mine.write_text("edited\n", encoding="utf-8")
        before = snapshot(self.project)
        self.assertEqual(self.install().returncode, 0)       # the dry run marks the file and does not compare the backup
        self.refused(self.install("--apply", "--force"), "differs from the earlier")
        self.assertEqual(snapshot(self.project), before)

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "symlink"), "no symbolic link on this system")
    def test_a_link_at_a_folder_a_file_or_a_backup_is_refused_also_with_force(self):
        away = self.tmp / "away"
        away.mkdir()
        for rel in (".agents", self.SKILL, self.SKILL + ".kumite-bak"):
            link = self.project / rel
            link.parent.mkdir(parents=True, exist_ok=True)
            if rel.endswith("-bak"):
                (self.project / self.SKILL).write_text("mine\n", encoding="utf-8")
            link.symlink_to(away)
            for args in ((), ("--apply",), ("--apply", "--force")):
                with self.subTest(link=rel, args=args):
                    self.refused(self.install(*args), "refusing to write through the link")
            link.unlink()
        self.assertEqual(files(away), [])

    def test_skills_needs_a_target_and_the_codex_harness(self):
        for args in (("--harness", "codex"), ("--harness", "copilot", "--target", str(self.project)),
                     ("--harness", "claude-code", "--target", str(self.project))):
            with self.subTest(args=args):
                r = run("install.py", "--skills", "--apply", *args)
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertIn("--skills", r.stderr.splitlines()[-1])
        self.assertEqual(files(self.project), [])

    def test_without_skills_the_plan_is_the_guard_only(self):
        r = run("install.py", "--harness", "codex", "--target", str(self.project))
        self.assertEqual([l for l in r.stdout.splitlines() if l.startswith("would write ")], ["would write " + p for p in codex()])

    def test_the_commands_of_the_lead_text_hold_their_flags(self):
        # Wrong version: a read-only reviewer without approval_policy="never", which an automatic approvals reviewer let write.
        text = (ROOT / CODEX_TOP / ".agents/kumite/lead.md").read_text(encoding="utf-8")
        commands = [l.strip() for l in text.splitlines() if l.strip().startswith("python3 <kit>/tools/run_limited.py")]
        start = "python3 <kit>/tools/run_limited.py --minutes 60 --stdin <brief> --exit-file <answer>.exit -- "
        nested = ["--ignore-user-config", "-c 'approval_policy=\"never\"'", "-c 'model_reasoning_effort=\"high\"'", "-C <folder>", "-o <answer> -"]
        ends = (" -o <answer> - > <answer>.log 2>&1",) * 2 + (" > <answer> 2> <answer>.log",)      # the header of a run is in its log
        wanted = (["codex exec -m <id> -s workspace-write"] + nested,
                  ["codex exec -m <id> -s read-only", "-c project_doc_max_bytes=0"] + nested,
                  ["env CLAUDE_CODE_DISABLE_ATTACHMENTS=1 claude -p --model <id>", "--tools Read,Grep,Glob", "--strict-mcp-config",
                   '--setting-sources ""', "--output-format json", "> <answer>"])
        self.assertEqual(len(commands), len(wanted))
        for command, parts, end in zip(commands, wanted, ends):
            self.assertTrue(command.endswith(end), command)
            self.assertTrue(command.startswith(start + parts[0]), command)
            for part in parts:
                self.assertIn(part, command)
        self.assertIn("git -C <lead worktree> merge --ff-only <reviewed sha>", text)
        for bad in ("danger-full-access", "--dangerously", "--full-auto"):
            self.assertNotIn(bad, text)

    def test_the_lead_text_names_the_rules_that_it_replaces(self):
        text = (ROOT / CODEX_TOP / ".agents/kumite/lead.md").read_text(encoding="utf-8")
        for name in ("Where this page and a skill differ, this page holds on Codex.", "`docs/rare-cases.md`, part 3",
                     "`quick-lane.md`, step 4", "`spar.md`, step 1", "`spar.md`, step 2", "make no commit; `Commits: none`"):
            self.assertIn(name, text)
        note = (ROOT / CODEX_TOP / self.SKILL).read_text(encoding="utf-8")
        self.assertIn("`.agents/kumite/lead.md`", note)
        self.assertIn("Where it and a skill differ, it holds.", note)

    def test_the_lead_text_says_what_to_do_when_the_nested_run_does_not_start(self):
        # Wrong version: an agent that can write stands in for the reviewer, and the unit is merged.
        text = (ROOT / CODEX_TOP / ".agents/kumite/lead.md").read_text(encoding="utf-8")
        part = text.split("### If the nested run does not start\n", 1)[1].split("\n### ", 1)[0]
        self.assertEqual(" ".join(part.split()), (
            "In a test under a user's own permission profile a nested `codex exec` did not start, also after an approval: "
            "`sandbox_apply: Operation not permitted`. The approved command was still in the sandbox of that profile. This "
            "part holds only for a start that failed: the error above, or an `<answer>.log` without the header of the run. "
            "For any other missing answer (a time-out, a safeguard, a failure after the header) `quick-lane.md`, `spar.md` "
            "and `conduct.md` hold as written: look at the partial work first, and count the run as they say. 1. Tell the "
            "user that the run did not start, with its error text. 2. Print the exact command with every path and the model "
            "id filled in, also the log at its end, for the user to run in a second terminal. Give `<answer>` a new name: "
            "`run_limited.py` refuses an exit file that exists. 3. Wait until the new `<answer>.exit` is there. Then read "
            "it, `<answer>` and `<answer>.log` by the same rules as above. An agent that can write never counts as the "
            "read-only reviewer. With no answer the unit is not merged."))

    def test_the_lead_text_says_when_a_review_under_the_users_own_profile_counts(self):
        # Wrong version: the protection is dropped and nothing says what is lost or when no review counts.
        text = (ROOT / CODEX_TOP / ".agents/kumite/lead.md").read_text(encoding="utf-8")
        self.assertIn(
            "What is lost: the user's own settings, hooks and tools, and rules of the checkout, can then reach the reviewer. "
            "So ask the user first. `<answer>.log` must show a read-only sandbox and `approval: never`, else no review counts.",
            text.split("## Denied folders\n", 1)[1].split("\n## ", 1)[0])

    def test_the_texts_say_that_a_model_answers_with_auto_review(self):
        for rel in (CODEX_TOP + ".agents/kumite/lead.md", "docs/harnesses.md"):
            with self.subTest(file=rel):
                text = " ".join((ROOT / rel).read_text(encoding="utf-8").split())
                self.assertIn('With `approvals_reviewer = "auto_review"` in the Codex settings a model answers', text)
                self.assertIn("it approved a commit, a push to a local remote and a write outside the folder. "
                              '`approvals_reviewer = "user"` puts the person in charge.', text)

    def test_no_claude_alias_resolves_under_codex(self):
        sys.path.insert(0, str(ROOT))
        from kumite_models import reader
        data = json.loads((ROOT / "kit" / "models.default.json").read_text(encoding="utf-8"))["harness_roles"]["codex"]
        self.assertEqual(sorted(data), sorted(reader.ROLES))
        for role, model in data.items():
            self.assertTrue(model.startswith("gpt-"), role)


class InstallTests(unittest.TestCase):
    CASES = (("claude-code", CLAUDE), ("copilot", None), ("codex", None))

    def expected(self, harness):
        return {"claude-code": CLAUDE, "copilot": None, "codex": None}[harness] or (codex() if harness == "codex" else copilot())

    def test_dry_run(self):
        for harness, _ in self.CASES:
            with tempfile.TemporaryDirectory() as tmp:
                r = run("install.py", "--harness", harness, "--target", tmp)
                self.assertEqual(r.returncode, 0, r.stderr)
                got = [l[len("would write "):] for l in r.stdout.splitlines() if l.startswith("would write ")]
                self.assertEqual(got, self.expected(harness))
                self.assertEqual(files(tmp), [])

    def test_claude_code_prints_documented_plugin_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = run("install.py", "--harness", "claude-code", "--target", tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("claude plugin marketplace add alecuvalentin22/kumite", r.stdout)
            self.assertIn("claude plugin install kumite@kumite", r.stdout)

    def test_apply_and_refuse(self):
        for harness, _ in self.CASES:
            with tempfile.TemporaryDirectory() as tmp:
                r = run("install.py", "--harness", harness, "--target", tmp, "--apply")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(files(tmp), self.expected(harness))
                r = run("install.py", "--harness", harness, "--target", tmp, "--apply")
                self.assertEqual(r.returncode, 1)
                r = run("install.py", "--harness", harness, "--target", tmp, "--apply", "--force")
                self.assertEqual(r.returncode, 0, r.stderr)

    def test_force_saves_the_existing_file_as_kumite_bak_and_nothing_else_is_saved(self):
        for harness, _ in self.CASES:
            with tempfile.TemporaryDirectory() as tmp:
                first = self.expected(harness)[0]
                mine = Path(tmp) / first
                mine.parent.mkdir(parents=True, exist_ok=True)
                mine.write_text("my own file\n", encoding="utf-8")
                r = run("install.py", "--harness", harness, "--target", tmp, "--apply")
                self.assertEqual(r.returncode, 1)
                self.assertEqual(mine.read_text(encoding="utf-8"), "my own file\n")
                self.assertEqual(files(tmp), [first])                                   # refused before writing anything
                r = run("install.py", "--harness", harness, "--target", tmp, "--apply", "--force")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(Path(str(mine) + ".kumite-bak").read_text(encoding="utf-8"), "my own file\n")
                self.assertNotEqual(mine.read_text(encoding="utf-8"), "my own file\n")
                self.assertEqual([f for f in files(tmp) if f.endswith(".kumite-bak")], [first + ".kumite-bak"])

    def test_a_second_force_keeps_the_first_backup_with_the_users_original_text(self):
        for harness, _ in self.CASES:
            with tempfile.TemporaryDirectory() as tmp:
                first = self.expected(harness)[0]
                mine = Path(tmp) / first
                mine.parent.mkdir(parents=True, exist_ok=True)
                mine.write_text("my own file\n", encoding="utf-8")
                for _ in range(2):
                    r = run("install.py", "--harness", harness, "--target", tmp, "--apply", "--force")
                    self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(Path(str(mine) + ".kumite-bak").read_text(encoding="utf-8"), "my own file\n")
                self.assertNotEqual(mine.read_text(encoding="utf-8"), "my own file\n")
    def test_a_forced_overwrite_never_loses_a_file_that_the_earlier_backup_does_not_hold(self):
        for harness, _ in self.CASES:
            with tempfile.TemporaryDirectory() as tmp:
                first = self.expected(harness)[0]
                mine = Path(tmp) / first
                mine.parent.mkdir(parents=True, exist_ok=True)
                mine.write_text("one\n", encoding="utf-8")
                self.assertEqual(run("install.py", "--harness", harness, "--target", tmp, "--apply", "--force").returncode, 0)
                mine.write_text("two\n", encoding="utf-8")           # edited after the first install
                r = run("install.py", "--harness", harness, "--target", tmp, "--apply", "--force")
                self.assertEqual(r.returncode, 1)
                self.assertIn("differs from the earlier", r.stderr)
                self.assertEqual(mine.read_text(encoding="utf-8"), "two\n")
                Path(str(mine) + ".kumite-bak").unlink()                # the user moves the backup away
                self.assertEqual(run("install.py", "--harness", harness, "--target", tmp, "--apply", "--force").returncode, 0)
                self.assertEqual(Path(str(mine) + ".kumite-bak").read_text(encoding="utf-8"), "two\n")

    def forced(self, harness, at_dest, at_backup):
        """(run, first, last, changed) of a forced run where the last file to be written has `at_dest` and `at_backup`
        beside it, and the first is a user's file without a backup. `changed`: did any path, content or time change?"""
        paths = self.expected(harness)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        first, last = Path(tmp.name) / paths[0], Path(tmp.name) / paths[-1]
        self.assertEqual(run("install.py", "--harness", harness, "--target", tmp.name, "--apply").returncode, 0)
        first.write_bytes(b"first\n")
        for path, make in ((last, at_dest), (Path(str(last) + ".kumite-bak"), at_backup)):
            if make is not None:
                if path.exists():
                    path.unlink()
                make(path)
        odd = (str(last), str(last) + ".kumite-bak")
        before = self.tree(tmp.name, odd)
        r = run("install.py", "--harness", harness, "--target", tmp.name, "--apply", "--force")
        return r, first, last, before != self.tree(tmp.name, odd)

    def test_force_refuses_before_any_write_when_no_readable_copy_would_stand_beside(self):
        # Wrong version: only a regular backup is compared, so a folder of that name lets the file be overwritten.
        def own(path):
            path.write_bytes(b"own\n")

        def locked(path):
            own(path)
            path.chmod(0)

        def second_name(path):
            os.link(str(path)[:-len(".kumite-bak")], str(path))
        no_copy = "stands at %s.kumite-bak, so it is no copy; move that away first"
        odd = "something that is not a regular file "
        cases = [("folder as backup", own, Path.mkdir, odd + no_copy),
                 ("hard link as backup", own, second_name, "%s.kumite-bak is the same file under a second name, so it is no copy; move that away first"),
                 ("folder as file", Path.mkdir, None, odd + "stands there")]
        if hasattr(os, "mkfifo"):
            cases.append(("pipe as backup", own, lambda p: os.mkfifo(str(p)), odd + no_copy))
        if os.name != "nt" and getattr(os, "geteuid", lambda: 1)() != 0:
            cases += [("unreadable backup", own, locked, "a file that cannot be read " + no_copy),
                      ("unreadable file", locked, None, "a file that cannot be read stands there"),
                      ("unreadable file, folder as backup", locked, Path.mkdir, "a file that cannot be read stands there")]
        for harness, _ in self.CASES:
            for what, at_dest, at_backup, reason in cases:
                with self.subTest(harness=harness, what=what):
                    r, first, last, changed = self.forced(harness, at_dest, at_backup)
                    line = reason % last.name if "%s" in reason else reason
                    self.assertEqual((r.returncode, r.stderr), (1, "refusing to overwrite %s: %s\n" % (self.expected(harness)[-1], line)))
                    self.assertFalse(changed)
                    self.assertEqual(first.read_bytes(), b"first\n")
                    if last.is_file():
                        last.chmod(0o600)
                        self.assertEqual(last.read_bytes(), b"own\n")

    def kit_bytes(self, harness, target):
        """{path: the bytes that belong there}, from the names alone: the plan of the installer is what is judged."""
        base = {"claude-code": ".claude/", "copilot": ".github/", "codex": ""}[harness]
        top = ROOT / "harnesses" / harness / "composed" / (".github" if harness == "copilot" else "")
        found = {base + path.relative_to(top).as_posix(): path for path, _, _ in composed(ROOT)
                 if top in path.parents and harness != "codex"}      # codex without --skills: the guard only
        if harness != "claude-code":
            found[base + "kumite/hooks/guard_hook.py"] = ROOT / "hooks" / "guard_hook.py"
            found.update({base + "kumite/guard/" + path.name: path for path in (ROOT / "guard").glob("*.py")})
        if harness == "copilot":
            found.update({base + rel: top / rel for rel in ("copilot-instructions.md", "hooks/kumite-guard.json")})
        found = {rel: path.read_bytes() for rel, path in found.items()}
        if harness == "codex":
            text = (ROOT / "harnesses" / "codex" / "hooks.json").read_text(encoding="utf-8")
            hook = str(Path(target).resolve() / "kumite" / "hooks" / "guard_hook.py")
            found["hooks.json"] = (json.dumps(json.loads(text.replace("{guard_hook}", hook)), indent=2) + "\n").encode("utf-8")
        self.assertEqual(sorted(found), self.expected(harness))
        return found

    def test_force_still_writes_where_nothing_is_lost(self):
        def own(path):
            path.write_bytes(b"own\n")
        for harness, _ in self.CASES:
            for what, at_dest, at_backup, saved in (("changed, no backup", own, None, b"own\n"), ("changed, equal backup", own, own, b"own\n"),
                                                    ("the kit's bytes, folder as backup", None, Path.mkdir, None)):
                with self.subTest(harness=harness, what=what):
                    r, first, last, _ = self.forced(harness, at_dest, at_backup)
                    self.assertEqual((r.returncode, r.stderr), (0, ""))
                    self.assertEqual(Path(str(first) + ".kumite-bak").read_bytes(), b"first\n")
                    root = Path(str(first)[:-len(self.expected(harness)[0])])
                    for rel, text in self.kit_bytes(harness, root).items():        # each file has its own text, not another's
                        self.assertEqual((root / rel).read_bytes(), text, rel)
                    if at_backup is Path.mkdir:
                        self.assertTrue(stat.S_ISDIR(os.lstat(str(last) + ".kumite-bak").st_mode))
                    if saved:
                        self.assertEqual(Path(str(last) + ".kumite-bak").read_bytes(), saved)

    def test_a_changed_file_with_a_second_name_is_refused_before_any_write(self):
        # Wrong version: only a link between a file and its own backup is looked for, so writing one agent changes another.
        for harness, _ in self.CASES:
            paths = self.expected(harness)
            for what, other in (("a file of the user", "mine.txt"), ("another file of the kit", paths[1])):
                with self.subTest(harness=harness, what=what), tempfile.TemporaryDirectory() as tmp:
                    self.assertEqual(run("install.py", "--harness", harness, "--target", tmp, "--apply").returncode, 0)
                    last, other = Path(tmp) / paths[-1], Path(tmp) / other
                    (Path(tmp) / paths[0]).write_bytes(b"first\n")
                    last.write_bytes(b"own\n")
                    if other.exists():
                        other.unlink()
                    os.link(str(last), str(other))
                    before = self.tree(tmp)
                    r = run("install.py", "--harness", harness, "--target", tmp, "--apply", "--force")
                    self.assertEqual((r.returncode, len(r.stderr.splitlines())), (1, 1), r.stderr)
                    self.assertIn("it has 2 names (hard links)", r.stderr)
                    self.assertIn("put a copy of it in its place first", r.stderr)
                    self.assertEqual(self.tree(tmp), before)
                    last.unlink()                               # the allowed twin: what the message says, a copy with one name
                    last.write_bytes(b"own\n")
                    if what == "another file of the kit":
                        other.unlink()
                    r = run("install.py", "--harness", harness, "--target", tmp, "--apply", "--force")
                    self.assertEqual((r.returncode, r.stderr), (0, ""))
                    self.assertEqual(last.read_bytes(), self.kit_bytes(harness, tmp)[paths[-1]])
                    if what == "a file of the user":
                        self.assertEqual(other.read_bytes(), b"own\n")

    def test_the_kits_own_text_under_a_second_name_is_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run("install.py", "--harness", "codex", "--target", tmp, "--apply").returncode, 0)
            os.link(str(Path(tmp) / "hooks.json"), str(Path(tmp) / "second"))
            self.assertEqual(run("install.py", "--harness", "codex", "--target", tmp, "--apply", "--force").returncode, 0)

    def test_a_file_that_holds_the_kits_text_is_never_opened_for_writing(self):
        # Wrong versions: it is written again, so a write that fails empties it under its other names too; only one with a
        # second name is left alone; it is said to be written; it is saved although nothing replaces it.
        import install
        real, opened = open, []

        def full(path, mode="r", *args, **more):                # a full disk: the file is emptied, then the write fails
            if not set(mode) & set("wax+"):
                return real(path, mode, *args, **more)
            opened.append(os.path.basename(str(path)))
            real(path, mode, *args, **more).close()
            raise OSError(errno.ENOSPC, "x")

        def forced(tmp):
            out = io.StringIO()
            del opened[:]
            with mock.patch.object(io, "open", full), mock.patch.object(install, "open", full, create=True), \
                    contextlib.redirect_stdout(out):
                try:
                    code = install.main(["--harness", "codex", "--target", tmp, "--apply", "--force"])
                except OSError as exc:
                    code = exc.errno
            return code, [line for line in out.getvalue().splitlines() if line.startswith(("wrote", "saved", "unchanged"))]
        for second in (True, False):
            with self.subTest(second=second), tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(run("install.py", "--harness", "codex", "--target", tmp, "--apply").returncode, 0)
                if second:
                    os.link(str(Path(tmp) / "hooks.json"), str(Path(tmp) / "second"))
                before = self.tree(tmp)
                code, lines = forced(tmp)
                self.assertEqual(self.tree(tmp), before)
                self.assertEqual((code, opened), (0, []))
                self.assertEqual(lines, ["unchanged %s (it holds the kit's text)" % rel for rel in self.expected("codex")])
                for name in ("hooks.json", "hooks.json.kumite-bak"):        # the twin: a changed file is opened, and fails
                    (Path(tmp) / name).unlink() if name == "hooks.json" else None
                    (Path(tmp) / name).write_bytes(b"own\n")
                self.assertEqual(forced(tmp), (errno.ENOSPC, []))
                self.assertEqual(opened, ["hooks.json"])

    def test_a_failed_look_is_never_taken_for_an_absent_file(self):
        # Wrong version: os.path.lexists, which answers False on any error. (Path.exists of Python 3.13 raises PermissionError.)
        import install
        real = os.lstat
        for name in ("hooks.json", "hooks.json.kumite-bak"):
            for options in ([], ["--apply"], ["--apply", "--force"]):
                failed_at = 1
                while True:                                     # the first look at the file fails, then the second, and so on
                    looks = [0]

                    def lstat(path, *args, **more):
                        if os.path.basename(str(path)) == name:
                            looks[0] += 1
                            if looks[0] == failed_at:
                                raise PermissionError(13, "x")
                        return real(path, *args, **more)
                    out, err = io.StringIO(), io.StringIO()
                    with self.subTest(name=name, options=options, failed_at=failed_at), tempfile.TemporaryDirectory() as tmp:
                        for own in ("hooks.json", "hooks.json.kumite-bak"):
                            (Path(tmp) / own).write_bytes(b"own\n")
                        before = self.tree(tmp)
                        with mock.patch.object(os, "lstat", lstat), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                            code = install.main(["--harness", "codex", "--target", tmp] + options)
                        if looks[0] < failed_at:                # no look failed: the twin
                            self.assertEqual(code, 1 if options == ["--apply"] else 0)
                            break
                        self.assertEqual(self.tree(tmp), before)
                        if code == 0:
                            self.assertEqual(options, [])
                            self.assertIn("would write hooks.json (a file that cannot be read stands there)\n", out.getvalue())
                        else:
                            self.assertRegex(err.getvalue(), "cannot (look at|be read)|cannot be compared")
                    failed_at += 1
                self.assertGreater(failed_at, 2 if name == "hooks.json" or "--force" in options else 1)

    @unittest.skipIf(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0, "the mode of a folder stops nobody")
    def test_a_later_folder_that_takes_no_file_leaves_the_earlier_ones_written_and_loses_nothing(self):
        # The limit that docs/reference.md and docs/harnesses.md state.
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run("install.py", "--harness", "claude-code", "--target", tmp, "--apply").returncode, 0)
            first, last = Path(tmp) / CLAUDE[0], Path(tmp) / CLAUDE[-1]
            for path in (first, last):
                path.write_bytes(b"own\n")
            self.addCleanup(lambda: last.parent.exists() and last.parent.chmod(0o755))
            last.parent.chmod(0o555)
            r = run("install.py", "--harness", "claude-code", "--target", tmp, "--apply", "--force")
            last.parent.chmod(0o755)
            self.assertEqual(r.returncode, 1)
            self.assertEqual(first.read_bytes(), self.kit_bytes("claude-code", tmp)[CLAUDE[0]])
            self.assertEqual((Path(str(first) + ".kumite-bak").read_bytes(), last.read_bytes()), (b"own\n", b"own\n"))
        for name in ("docs/reference.md", "docs/harnesses.md"):
            text = " ".join((ROOT / name).read_text(encoding="utf-8").split())
            self.assertIn("files are looked at before the first write", text)
            self.assertIn("the files before it stay written", text)
            self.assertRegex(text, "[Nn]o changed file is lost")
            self.assertNotIn("if it cannot be saved there, nothing is written", text)

    def test_what_is_printed_about_hooks_json_is_what_happens(self):
        said = ("An existing hooks.json is never merged: with --force a changed one is saved as hooks.json.kumite-bak first.\n"
                "If hooks.json.kumite-bak already exists and hooks.json differs from both it and the kit's text, --force refuses.")
        for text, code in ((None, 0), (b"other\n", 1), (b"theirs\n", 0)):        # the kit's text, a third text, the backup's text
            with self.subTest(text=text), tempfile.TemporaryDirectory() as tmp:
                self.assertIn(said, run("install.py", "--harness", "codex", "--target", tmp, "--apply").stdout)
                (Path(tmp) / "hooks.json.kumite-bak").write_bytes(b"theirs\n")
                if text:
                    (Path(tmp) / "hooks.json").write_bytes(text)
                self.assertEqual(run("install.py", "--harness", "codex", "--target", tmp, "--apply", "--force").returncode, code)
        for text in (None, b"other\n"):              # no backup is there: only a changed file gets one
            with self.subTest(text=text, backup=False), tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(run("install.py", "--harness", "codex", "--target", tmp, "--apply").returncode, 0)
                if text:
                    (Path(tmp) / "hooks.json").write_bytes(text)
                r = run("install.py", "--harness", "codex", "--target", tmp, "--apply", "--force")
                self.assertEqual((r.returncode, "saved hooks.json.kumite-bak\n" in r.stdout), (0, bool(text)))
                self.assertEqual([f for f in files(tmp) if f.endswith(".kumite-bak")], ["hooks.json.kumite-bak"] if text else [])

    def forced_with(self, **patched):
        """(exit code or error, hooks.json, its backup) of a forced Codex run in this process, with names of `install` replaced."""
        import install
        with tempfile.TemporaryDirectory() as tmp:
            mine = Path(tmp) / "hooks.json"
            mine.write_bytes(b"own\n")
            with mock.patch.multiple(install, create=True, **patched), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                try:
                    code = install.main(["--harness", "codex", "--target", tmp, "--apply", "--force"])
                except OSError as exc:
                    code = exc.__class__
            backup = Path(str(mine) + ".kumite-bak")
            return code, mine.read_bytes(), backup.read_bytes() if backup.exists() else None

    def test_a_backup_is_made_only_where_nothing_stands_and_is_read_back(self):
        # Wrong versions: a backup opened with "wb"; a backup that is written and not compared.
        def came_since(path, mode):                                 # another program saves there between the look and the write
            Path(path).write_bytes(b"theirs\n")
            return open(path, mode)

        def lost(path, mode):                                       # the write reports success and keeps nothing
            open(path, mode).close()
            return io.BytesIO()
        self.assertEqual(self.forced_with(open=came_since), (FileExistsError, b"own\n", b"theirs\n"))
        self.assertEqual(self.forced_with(open=lost), (1, b"own\n", b""))
        code, now, backup = self.forced_with(open=open)
        self.assertEqual((code, backup), (0, b"own\n"))
        self.assertNotEqual(now, b"own\n")

    def test_a_file_that_came_since_the_look_is_not_touched_without_force(self):
        # Wrong versions: an absent file written with "wb"; a file that came before the write saved and replaced without --force; one with the kit's own bytes passed over.
        import install
        real = install.unsaved

        def at_the_write(path, mode):
            Path(path).write_bytes(b"theirs\n")
            return open(path, mode)

        def after_the_look(dest, new, saved=False):
            found = real(dest, new, saved)
            if dest.name == "hooks.json" and not dest.exists():
                dest.write_bytes(theirs or new)
            return found
        for patched, theirs in (({"open": at_the_write}, b"theirs\n"), ({"unsaved": after_the_look}, b"theirs\n"), ({"unsaved": after_the_look}, None)):
            with self.subTest(patched=sorted(patched), theirs=theirs), tempfile.TemporaryDirectory() as tmp:
                err = io.StringIO()
                with mock.patch.multiple(install, create=True, **patched), \
                        contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                    code = install.main(["--harness", "codex", "--target", tmp, "--apply"])
                self.assertEqual((code, err.getvalue()),
                                 (1, "stopped before hooks.json: a file came there during the run; it is not touched\n"))
                self.assertEqual(files(tmp), ["hooks.json"])
                if theirs:
                    self.assertEqual((Path(tmp) / "hooks.json").read_bytes(), theirs)

    def test_the_dry_run_marks_each_path_that_does_not_hold_the_kits_file(self):
        # Wrong version: every file that is there is marked, also the kit's own.
        for harness, _ in self.CASES:
            with self.subTest(harness=harness), tempfile.TemporaryDirectory() as tmp:
                paths = self.expected(harness)
                self.assertEqual(run("install.py", "--harness", harness, "--target", tmp, "--apply").returncode, 0)
                (Path(tmp) / paths[0]).write_bytes(b"own\n")
                (Path(tmp) / paths[1]).unlink()
                (Path(tmp) / paths[2]).unlink()
                (Path(tmp) / paths[2]).mkdir()
                marks = {paths[0]: " (a different file stands there)", paths[2]: " (something that is not a regular file stands there)"}
                if os.name != "nt" and getattr(os, "geteuid", lambda: 1)() != 0:
                    (Path(tmp) / paths[3]).chmod(0)
                    marks[paths[3]] = " (a file that cannot be read stands there)"
                odd = (str(Path(tmp) / paths[3]),)
                before = self.tree(tmp, odd)
                r = run("install.py", "--harness", harness, "--target", tmp)
                self.assertEqual((r.returncode, r.stderr), (0, ""))
                self.assertEqual([l for l in r.stdout.splitlines() if l.startswith("would write ")],
                                 ["would write " + p + marks.get(p, "") for p in paths])
                self.assertEqual(self.tree(tmp, odd), before)

    def test_the_uninstall_text_warns_about_a_marked_file(self):
        doc, readme = (" ".join((ROOT / name).read_text(encoding="utf-8").split()) for name in ("docs/harnesses.md", "README.md"))
        claude, copilot = doc.split("## Claude Code")[1].split("## Copilot CLI")
        for text, phrases in (
                (claude, ("1. Take the dry run of kit 0.1.13 or later, also when you installed an older kit", "marks nothing",
                          "2. Delete the paths that it lists without a mark.", "3. Copy each marked file to a folder outside the project.",
                          "4. Only then look at each `<name>.kumite-bak`, and rename it back",
                          "Warning: a line such as `would write <name> (a different file stands there)` marks a path that does not hold the kit's text.",
                          "It may be your own file: look at it before you delete it.", "the tool cannot tell these apart",
                          "Not each thing named `<name>.kumite-bak` is a copy that the installer made")),
                (claude, ("A file that already holds the kit's text is left as it is, whatever stands at that name; only a symbolic link there is always refused.",)),
                (copilot, ("the dry run of kit 0.1.13 or later, delete the unmarked paths, copy each marked file elsewhere, and only then rename a `.kumite-bak` back",)),
                (readme, ("take the dry run of kit 0.1.13 or later (an older one marks nothing) and delete the paths that it lists without a mark.",
                          "A marked one may be your own file: keep a copy of it elsewhere first, and only then restore a `.kumite-bak` over it",
                          "A plugin install: run `claude plugin uninstall kumite@kumite` (Claude Code) or `copilot plugin uninstall kumite` (Copilot)."))):
            at = [text.find(phrase) for phrase in phrases]          # each is there, and in this order
            self.assertNotIn(-1, at, phrases)
            self.assertEqual(at, sorted(at))

    def test_codex_hooks_json_runs_the_installed_guard_hook_on_both_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = run("install.py", "--harness", "codex", "--target", tmp, "--apply")
            self.assertEqual(r.returncode, 0, r.stderr)
            hooks = json.loads((Path(tmp) / "hooks.json").read_text(encoding="utf-8"))["hooks"]
            self.assertEqual(sorted(hooks), ["PostToolUse", "UserPromptSubmit"])
            installed = (Path(tmp).resolve() / "kumite" / "hooks" / "guard_hook.py")
            for entries in hooks.values():
                self.assertEqual(len(entries), 1)
                (handler,) = entries[0]["hooks"]
                self.assertEqual(sorted(handler), ["command", "statusMessage", "timeout", "type"])
                self.assertEqual(handler["type"], "command")
                self.assertEqual(handler["command"], "python3 %s --harness codex || exit 0" % installed)
            self.assertTrue(installed.is_file())

    def test_codex_default_target_is_codex_home_and_a_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, CODEX_HOME=str(Path(tmp) / "ch"), HOME=str(Path(tmp) / "home"))
            r = subprocess.run([sys.executable, "install.py", "--harness", "codex"], cwd=str(ROOT), env=env,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("target: " + str(Path(tmp) / "ch"), r.stdout)
            self.assertFalse((Path(tmp) / "ch").exists())
            env.pop("CODEX_HOME")
            r = subprocess.run([sys.executable, "install.py", "--harness", "codex"], cwd=str(ROOT), env=env,
                               capture_output=True, text=True)
            self.assertIn("target: " + str(Path(tmp) / "home" / ".codex"), r.stdout)
            self.assertFalse((Path(tmp) / "home" / ".codex").exists())

    def test_codex_install_does_not_merge_an_existing_hooks_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            mine = Path(tmp) / "hooks.json"
            mine.write_text('{"hooks": {}}\n', encoding="utf-8")
            r = run("install.py", "--harness", "codex", "--target", tmp, "--apply")
            self.assertEqual(r.returncode, 1)
            self.assertIn("hooks.json", r.stderr)
            self.assertEqual(mine.read_text(encoding="utf-8"), '{"hooks": {}}\n')

    def test_the_installed_codex_hook_answers_a_prompt_event_from_a_rollout(self):
        with tempfile.TemporaryDirectory() as tmp:
            home, project = Path(tmp) / "ch", Path(tmp) / "project"
            project.mkdir()
            r = run("install.py", "--harness", "codex", "--target", str(home), "--apply")
            self.assertEqual(r.returncode, 0, r.stderr)
            rollout = home / "sessions" / "2000" / "01" / "01" / "rollout-2000-01-01T00-00-00-s1.jsonl"
            rollout.parent.mkdir(parents=True)
            rollout.write_text(json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": {
                "last_token_usage": {"input_tokens": 300000}}}}) + "\n", encoding="utf-8")
            payload = {"session_id": "s1", "transcript_path": None, "cwd": str(project),
                       "hook_event_name": "UserPromptSubmit", "model": "m", "turn_id": "t"}
            env = dict(os.environ, CODEX_HOME=str(home), KUMITE_STATE_DIR=str(Path(tmp) / "state"))
            out = subprocess.run([sys.executable, str(home / "kumite" / "hooks" / "guard_hook.py"), "--harness", "codex"],
                                 input=json.dumps(payload), env=env, capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            answer = json.loads(out.stdout)["hookSpecificOutput"]
            self.assertEqual(answer["hookEventName"], "UserPromptSubmit")
            self.assertIn("300,000", answer["additionalContext"])
            bad = subprocess.run([sys.executable, str(home / "kumite" / "hooks" / "guard_hook.py"), "--harness", "codex"],
                                 input="{not json", env=env, capture_output=True, text=True)
            self.assertEqual((bad.returncode, bad.stdout), (0, ""))

    @staticmethod
    def readable(path, mode):
        """The bytes of a regular file, None for anything else and for a file that this user may not read."""
        try:
            return Path(path).read_bytes() if stat.S_ISREG(mode) else None
        except PermissionError:
            return None

    def tree(self, folder, odd=()):
        """{path: (content, modification time)} of the folder and every entry below it: a file's bytes, a link's target
        (links are not followed), None for a folder. As in `files`, what cannot be read is an error; only of the paths
        `odd` it is none; they have their number, mode, names, size and, where they can be read, bytes as content."""
        found, todo = {str(folder): (None, os.lstat(str(folder)).st_mtime_ns)}, [str(folder)]
        while todo:
            with os.scandir(todo.pop()) as entries:
                for entry in entries:
                    info = entry.stat(follow_symlinks=False)
                    if entry.path in odd:
                        content = (os.lstat(entry.path).st_ino, info.st_mode, os.lstat(entry.path).st_nlink, info.st_size,
                                   self.readable(entry.path, info.st_mode))
                    elif stat.S_ISDIR(info.st_mode):
                        todo.append(entry.path)
                        content = None
                    elif stat.S_ISLNK(info.st_mode):
                        content = os.readlink(entry.path)
                    elif stat.S_ISREG(info.st_mode):
                        content = Path(entry.path).read_bytes()
                    else:
                        raise AssertionError("%s is not a regular file, a link or a folder" % entry.path)
                    found[entry.path] = (content, info.st_mtime_ns)
        return found

    def test_the_tree_sees_a_changed_time_and_fails_on_what_it_cannot_look_at(self):
        with tempfile.TemporaryDirectory() as tmp:
            sub, file, link = Path(tmp) / "sub", Path(tmp) / "sub" / "a", Path(tmp) / "link"
            sub.mkdir()
            file.write_text("a", encoding="utf-8")
            os.symlink("sub", str(link))
            before = self.tree(tmp)
            self.assertEqual(sorted(before), sorted(map(str, (tmp, sub, file, link))))
            for path in (file, sub, tmp):
                times = os.stat(str(path))
                os.utime(str(path), ns=(times.st_atime_ns, times.st_mtime_ns + 10 ** 9))
                self.assertNotEqual(self.tree(tmp), before, path)
                os.utime(str(path), ns=(times.st_atime_ns, times.st_mtime_ns))
                self.assertEqual(self.tree(tmp), before)
            for odd in ((), (str(file),)):          # other bytes of the same size, with the old time
                before, times = self.tree(tmp, odd), os.stat(str(file))
                file.write_text("b", encoding="utf-8")
                os.utime(str(file), ns=(times.st_atime_ns, times.st_mtime_ns))
                self.assertNotEqual(self.tree(tmp, odd), before, odd)
                file.write_text("a", encoding="utf-8")
                os.utime(str(file), ns=(times.st_atime_ns, times.st_mtime_ns))
            real = os.scandir
            with mock.patch("os.scandir", lambda path: real(path if str(path) == tmp else str(path) + "-gone")), \
                    self.assertRaises(OSError):
                self.tree(tmp)                      # a folder that cannot be listed

            @contextlib.contextmanager
            def listed(path):                       # each entry is listed, and one of them cannot be looked at
                with real(path) as entries:
                    yield [mock.Mock(path=e.path, stat=mock.Mock(side_effect=PermissionError(e.path)))
                           if e.path == str(file) else e for e in entries]
            with mock.patch("os.scandir", listed), self.assertRaises(PermissionError):
                self.tree(tmp)
            if hasattr(os, "mkfifo"):
                os.mkfifo(str(sub / "pipe"))
                with self.assertRaises(AssertionError), mock.patch.object(Path, "read_bytes", return_value=b""):
                    self.tree(tmp)

    def refused_unwritten(self, base, harness, target, line, locked=None):
        """The dry run and the forced run both print the line alone, exit 1 and change nothing. The folder `locked` is
        opened only for the looks: what is below it is compared too."""
        def look():
            if locked is None:
                return self.tree(base)
            locked.chmod(0o700)
            try:
                return self.tree(base)
            finally:
                locked.chmod(0)
        before = look()
        for flags in ([], ["--apply"], ["--apply", "--force"]):
            r = run("install.py", "--harness", harness, "--target", str(target), *flags)
            self.assertEqual((r.returncode, r.stderr), (1, line + "\n"), flags)
            self.assertNotIn("would write", r.stdout)
            self.assertNotIn("wrote", r.stdout)
            self.assertEqual(look(), before)

    def test_a_link_below_the_target_is_never_written_through(self):
        for harness, _ in self.CASES:
            last = self.expected(harness)[-1]                       # the last to be written: all are looked at before a write
            folder = last.split("/")[0]
            parent = last.rsplit("/", 1)[0]
            for what, rel, kind in (("folder", folder, "folder"), ("nested folder", parent, "folder"), ("file", last, "file"),
                                    ("backup", last + ".kumite-bak", "file"), ("dangling folder", folder, None),
                                    ("dangling file", last, None), ("dangling backup", last + ".kumite-bak", None)):
                with self.subTest(harness=harness, what=what), tempfile.TemporaryDirectory() as tmp:
                    target, outside, link = Path(tmp) / "target", Path(tmp) / "outside", Path(tmp) / "target" / rel
                    link.parent.mkdir(parents=True)
                    if kind == "folder":
                        outside.mkdir()
                    elif kind == "file":
                        outside.write_text("mine\n", encoding="utf-8")
                    os.symlink(str(outside), str(link))
                    self.refused_unwritten(tmp, harness, target,
                                           "refusing to write through the link %s -> %s" % (link, outside))

    def test_a_linked_target_and_a_link_above_it_are_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            real, link = Path(tmp) / "real", Path(tmp) / "link"
            (real / "inner").mkdir(parents=True)
            os.symlink(str(real), str(link))
            for target, written in ((link, real), (link / "inner", real / "inner")):
                for harness, flags in (("codex", []), ("codex", ["--apply", "--force"])):
                    r = run("install.py", "--harness", harness, "--target", str(target), *flags)
                    self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue((written / "kumite" / "hooks" / "guard_hook.py").is_file())

    def test_a_path_that_cannot_be_looked_at_stops_before_any_write(self):
        with tempfile.TemporaryDirectory() as tmp:                  # a file where a folder must be: not "does not exist"
            (Path(tmp) / "kumite").write_text("mine\n", encoding="utf-8")
            path = Path(tmp) / "kumite" / "guard"
            self.refused_unwritten(tmp, "codex", tmp, "cannot look at %s (NotADirectoryError): nothing is written" % path)

    def blocked(self, target, paths, **patched):
        """(the answer of `blocked`, the paths it looked at) for these files, with these functions of `os` replaced."""
        import install
        looked, real = [], os.lstat

        def lstat(path):
            looked.append(Path(path).relative_to(target).as_posix())
            return real(path)
        with mock.patch.multiple(install.os, lstat=lstat, **patched):
            return install.blocked(Path(target), paths), looked

    def test_nothing_is_looked_at_below_a_folder_that_is_not_there(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "b").mkdir()
            for paths, want in ((["a/x/1", "a/x/2", "a/y/3"], ["a"]), (["b/1", "b/x/2", "b/x/y/3", "c"],
                                ["b", "b/1", "b/1.kumite-bak", "b/x", "c", "c.kumite-bak"])):
                self.assertEqual(self.blocked(tmp, paths), (None, want))
            os.symlink("nowhere", str(Path(tmp) / "b" / "x.kumite-bak"))    # a file that is not there hides no backup
            self.assertIn("refusing to write through the link", self.blocked(tmp, ["a/1", "b/x"])[0])

    @unittest.skipUnless(hasattr(os, "pathconf"), "no limit on the length of a path to ask for")
    def test_a_target_near_the_limit_of_a_path_is_no_fault_of_the_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            target, longest = os.path.realpath(tmp), os.pathconf(tmp, "PC_PATH_MAX")
            while len(target) < longest - 15:                       # .claude still fits, .claude/agents does not
                target += "/" + "d" * max(1, min(200, longest - 15 - len(target) - 1))
            os.lstat(tmp)
            with self.assertRaises(FileNotFoundError):
                os.lstat(target + "/.claude")
            with self.assertRaises(OSError) as caught:
                os.lstat(target + "/.claude/agents")
            self.assertEqual(caught.exception.errno, errno.ENAMETOOLONG)
            r = run("install.py", "--harness", "claude-code", "--target", target)
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            self.assertIn("would write .claude/agents/", r.stdout)

    def test_a_link_that_cannot_be_read_stops_before_any_write(self):
        import install
        for error in (FileNotFoundError, PermissionError):          # it is gone after the look, or nobody may read it
            for rel in ("kumite", "hooks.json", "hooks.json.kumite-bak"):
                with self.subTest(error=error.__name__, rel=rel), tempfile.TemporaryDirectory() as tmp:
                    link = Path(tmp) / rel
                    os.symlink("elsewhere", str(link))
                    before = self.tree(tmp)
                    for flags in ([], ["--apply"], ["--apply", "--force"]):
                        out, err = io.StringIO(), io.StringIO()
                        with mock.patch.object(install.os, "readlink", side_effect=error("x")), \
                                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                            code = install.main(["--harness", "codex", "--target", tmp] + flags)
                        self.assertEqual((code, err.getvalue()), (1, "cannot look at %s (%s): nothing is written\n"
                                                                     % (link, error.__name__)))
                        self.assertNotIn("would write", out.getvalue())
                    self.assertEqual(self.tree(tmp), before)

    @unittest.skipIf(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0, "a folder is never unreadable here")
    def test_an_unreadable_folder_stops_before_any_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            locked = Path(tmp) / "kumite"
            locked.mkdir()
            locked.chmod(0)
            try:
                self.refused_unwritten(tmp, "codex", tmp,
                                       "cannot look at %s (PermissionError): nothing is written" % (locked / "guard"), locked)
            finally:
                locked.chmod(0o700)
            self.assertEqual(files(tmp), [])


if __name__ == "__main__":
    unittest.main()
