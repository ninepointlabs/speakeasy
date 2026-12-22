"""Tests for the speakeasy CLI. Run: python3 -m unittest discover -s test

State and config go to a temporary XDG directory with notifications off, so
nothing touches your real tasks. The end-to-end test needs tmux.
"""

import atexit
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(ROOT, "bin", "speakeasy")
TMP = tempfile.mkdtemp(prefix="speakeasy-test-")
atexit.register(shutil.rmtree, TMP, True)
os.environ["XDG_STATE_HOME"] = os.path.join(TMP, "state")
os.environ["XDG_CONFIG_HOME"] = os.path.join(TMP, "config")
os.makedirs(os.path.join(TMP, "config", "speakeasy"))
FAKE = os.path.join(TMP, "fake-agent")
with open(FAKE, "w") as f:
    f.write('#!/bin/sh\necho "args: $*"\nsleep 1\necho finished\nexit 3\n')
os.chmod(FAKE, 0o755)
with open(os.path.join(TMP, "config", "speakeasy", "config.json"), "w") as f:
    json.dump({"notify": False, "quietSeconds": 2,
               "agents": {"fake": {"name": "Fake", "bin": FAKE, "prompt": "arg",
                                   "models": ["", "big"], "modelFlag": "--model"}}}, f)

loader = importlib.machinery.SourceFileLoader("speakeasy", CLI)
spec = importlib.util.spec_from_loader("speakeasy", loader)
se = importlib.util.module_from_spec(spec)
loader.exec_module(se)
# Tests run tmux on their own socket so they never see real tasks.
se.SOCKET = "speakeasy-test-%d" % os.getpid()


def make_task(tid="abc123", agent="claude", **kw):
    task = {"id": tid, "title": "Fix login", "prompt": "fix it", "agent": agent, "agentName": agent,
            "model": "", "cwd": TMP, "args": [], "status": "running", "detail": "", "unseen": False,
            "createdAt": se.now(), "updatedAt": se.now(), "exitCode": None, "sessionId": ""}
    task.update(kw)
    se.write_json(se.task_path(tid), task)
    return task


def hook(tid, event, payload=None, argv_payload=None):
    args = ["hook", tid, event] + ([json.dumps(argv_payload)] if argv_payload is not None else [])
    old = sys.stdin
    sys.stdin = io.StringIO(json.dumps(payload or {}))
    try:
        se.main(args)
    finally:
        sys.stdin = old
    return se.load_task(tid)


class Pure(unittest.TestCase):
    def test_first_line_skips_markdown_and_blank_lines(self):
        self.assertEqual(se.first_line("\n\n## Done\nmore"), "Done")
        self.assertEqual(se.first_line("x" * 200, 10), "x" * 9 + "…")

    def test_blocking_questions(self):
        self.assertIn("hooks", se.blocking_question("  Hooks need review\n 1 hook is new"))
        self.assertEqual(se.blocking_question("Do you trust the contents of this project?"), "Asks whether to trust this folder.")
        self.assertEqual(se.blocking_question("● OK"), "")
        self.assertIn("sign in", se.blocking_question("Sign in at this page:\n https://auth.meta.com/oauth/device/?code=AB-CD"))
        self.assertIn("trust", se.blocking_question("Do you trust this workspace?"))

    def test_codex_title_turn(self):
        self.assertTrue(se.is_codex_title_turn('{"title":"Tell a joke"}'))
        self.assertFalse(se.is_codex_title_turn("A normal reply"))
        self.assertFalse(se.is_codex_title_turn('{"title":"x","other":1}'))

    def test_describe_tool(self):
        self.assertEqual(se.describe_tool("Bash", {"command": "npm test\nmore"}), "run: npm test")
        self.assertEqual(se.describe_tool("Edit", {"file_path": "/a/b/app.py"}), "edit app.py")
        self.assertEqual(se.describe_tool("Write", {"file_path": "/a/new.txt"}), "write new.txt")
        self.assertEqual(se.describe_tool("Task", {}), "use Task")

    def test_claude_command_has_model_name_hooks_and_prompt_last(self):
        task = make_task(model="opus")
        argv, typed = se.build_command(task, se.agent_by_id("claude"))
        self.assertEqual(argv[1], "--model=opus")
        self.assertFalse(any("Fix login" in a for a in argv))  # no title in argv
        hooks = json.loads(argv[argv.index("--settings") + 1])["hooks"]
        self.assertIn("Stop", hooks)
        self.assertIn("PermissionRequest", hooks)
        self.assertIn(" hook abc123 Stop", hooks["Stop"][0]["hooks"][0]["command"])
        self.assertNotIn("fix it", argv)  # the prompt is typed in, never an argument
        self.assertEqual(typed, "fix it")

    def test_claude_settings_keep_hooks_on_when_the_user_disabled_them(self):
        argv, _ = se.build_command(make_task(), se.agent_by_id("claude"))
        settings = json.loads(argv[argv.index("--settings") + 1])
        self.assertIs(settings["disableAllHooks"], False)
        self.assertEqual(set(settings["hooks"]), {"SessionStart", "UserPromptSubmit", "PostToolUse",
                                                  "PermissionRequest", "Notification", "Stop"})

    def test_codex_command_sets_notify(self):
        argv, _ = se.build_command(make_task(agent="codex"), se.agent_by_id("codex"))
        notify = [a for a in argv if a.startswith("notify=")][0]
        self.assertEqual(json.loads(notify[len("notify="):])[-2:], ["abc123", "codex"])

    def test_prompt_delivery_modes(self):
        argv, _ = se.build_command(make_task(agent="antigravity", model="gemini-3.8-flash-low"), se.agent_by_id("antigravity"))
        self.assertIn("--model=gemini-3.8-flash-low", argv)
        self.assertNotIn("-i=fix it", argv)
        argv, typed = se.build_command(make_task(agent="crush"), se.agent_by_id("crush"))
        self.assertNotIn("fix it", argv)
        self.assertEqual(typed, "fix it")

    def test_effort_flags(self):
        argv, _ = se.build_command(make_task(effort="high"), se.agent_by_id("claude"))
        self.assertIn("--effort=high", argv)
        argv, _ = se.build_command(make_task(agent="codex", effort="xhigh"), se.agent_by_id("codex"))
        self.assertIn('model_reasoning_effort="xhigh"', argv)
        argv, _ = se.build_command(make_task(agent="antigravity", effort="high"), se.agent_by_id("antigravity"))
        self.assertFalse(any("effort" in a for a in argv))

    def test_codex_models_come_from_its_cache(self):
        path = os.path.join(TMP, "codex-models.json")
        se.write_json(path, {"models": [
            {"slug": "gpt-a", "display_name": "GPT-A", "visibility": "list",
             "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}, {"effort": "max"}]},
            {"slug": "gpt-b", "display_name": "GPT-B", "visibility": "list",
             "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}]},
            {"slug": "hidden", "visibility": "hide"}]})
        a = {"modelsFile": path, "modelLabels": {}, "modelEfforts": {}, "efforts": [], "effortArgs": ["x"]}
        se.read_models_file(a)
        self.assertEqual(a["models"], ["", "gpt-a", "gpt-b"])
        self.assertEqual(a["modelLabels"]["gpt-a"], "GPT-A")
        self.assertEqual(se.efforts_for(a, "gpt-a"), ["low", "high", "max"])
        self.assertEqual(se.efforts_for(a, ""), ["low", "high"])

    def test_claude_list_has_aliases_and_pinned_versions(self):
        claude = se.agent_by_id("claude")
        for m in ("opus", "opusplan", "opus[1m]", "claude-opus-4-6", "claude-fable-5-1"):
            self.assertIn(m, claude["models"])
        self.assertEqual(claude["modelLabels"]["opus"], "Opus · latest")

    def test_no_user_text_in_any_agent_argv(self):
        # Process arguments are readable by every user; titles and prompts stay out.
        builtin = {a["id"] for a in se.AGENTS}
        for agent in [a for a in se.agents() if a["id"] in builtin]:
            task = make_task(agent=agent["id"], title="--secret-title", prompt="-p secret prompt")
            argv, typed = se.build_command(task, agent)
            self.assertFalse(any("secret" in a for a in argv), (agent["id"], argv))
            self.assertEqual(typed, "-p secret prompt")

    def test_configured_arg_agents_still_keep_text_after_dashes(self):
        agent = dict(se.agent_by_id("fake"), prompt="arg")
        argv, _ = se.build_command(make_task(agent="fake", prompt="-x"), agent)
        self.assertEqual(argv[-2:], ["--", "-x"])

    def test_model_ids_from_other_programs_are_checked(self):
        for bad in ("--yolo", "-x", "a b", "", "x;rm"):
            self.assertIsNone(se.MODEL_ID.match(bad), bad)
        for good in ("gemini-3.8-flash-low", "opus[1m]", "gpt-5.5", "provider/model:tag"):
            self.assertIsNotNone(se.MODEL_ID.match(good), good)

    def test_task_ids_are_validated_before_touching_paths(self):
        with self.assertRaises(SystemExit):
            se.task_path("../../etc/passwd")

    def test_default_model_adds_no_flag(self):
        argv, _ = se.build_command(make_task(model=""), se.agent_by_id("claude"))
        self.assertFalse(any(a.startswith("--model") for a in argv))


class Hooks(unittest.TestCase):
    def test_claude_lifecycle(self):
        make_task(status="starting")
        t = hook("abc123", "SessionStart", {"session_id": "s-1"})
        self.assertEqual((t["status"], t["sessionId"]), ("running", "s-1"))
        hook("abc123", "PermissionRequest", {"tool_name": "Bash", "tool_input": {"command": "rm -rf build"}})
        t = hook("abc123", "Notification", {"notification_type": "permission_prompt", "message": "Claude needs your permission"})
        self.assertEqual((t["status"], t["detail"], t["unseen"]), ("needs-you", "Wants to run: rm -rf build", True))
        t = hook("abc123", "PostToolUse", {})
        self.assertEqual((t["status"], t["pendingAsk"]), ("running", ""))
        t = hook("abc123", "Stop", {"last_assistant_message": "## All tests pass\n\nDetails…"})
        self.assertEqual((t["status"], t["detail"]), ("ready", "All tests pass"))
        # The idle reminder after a finished turn is not news.
        t = hook("abc123", "Notification", {"notification_type": "idle_prompt", "message": "waiting"})
        self.assertEqual(t["status"], "ready")

    def test_finished_task_ignores_late_hooks(self):
        make_task(status="stopped")
        self.assertEqual(hook("abc123", "Stop", {"last_assistant_message": "hi"})["status"], "stopped")

    def test_codex_notify(self):
        make_task(agent="codex")
        t = hook("abc123", "codex", argv_payload={"type": "agent-turn-complete", "last-assistant-message": '{"title":"x"}'})
        self.assertEqual(t["status"], "running")
        t = hook("abc123", "codex", argv_payload={"type": "agent-turn-complete", "last-assistant-message": "Fixed it."})
        self.assertEqual((t["status"], t["detail"]), ("ready", "Fixed it."))


class Models(unittest.TestCase):
    def test_live_models_parse_and_cache(self):
        lister = os.path.join(TMP, "fake-lister")
        with open(lister, "w") as f:
            f.write('#!/bin/sh\necho "Fetching available models..."\n'
                    'printf "gem-fast\\tGem Fast (Low)\\ngem-pro\\tGem Pro\\n"\n')
        os.chmod(lister, 0o755)
        agent = {"id": "lister", "name": "Lister", "path": lister, "modelsCommand": []}
        models = se.fetch_models(agent)
        self.assertEqual([m["id"] for m in models], ["gem-fast", "gem-pro"])
        self.assertEqual(models[0]["label"], "Gem Fast (Low)")
        cached = se.load_json(se.models_cache_path("lister"), {})
        self.assertEqual(len(cached["models"]), 2)

    def test_failed_listing_keeps_the_old_cache(self):
        agent = {"id": "broken", "name": "Broken", "path": "/bin/false", "modelsCommand": []}
        self.assertIsNone(se.fetch_models(agent))
        self.assertFalse(os.path.exists(se.models_cache_path("broken")))

    def test_cursor_has_a_fixed_list(self):
        self.assertIn("composer-2.5", se.agent_by_id("cursor-agent")["models"])


class Settings(unittest.TestCase):
    def setUp(self):
        self.saved = se.load_json(se.CONFIG_PATH, {})

    def tearDown(self):
        se.write_json(se.CONFIG_PATH, self.saved)

    def test_hide_and_show_keep_other_config(self):
        se.main(["agents", "--hide=crush", "--hide=hermes"])
        self.assertTrue(se.agent_by_id("crush")["hidden"])
        se.main(["agents", "--show=crush"])
        cfg = se.load_json(se.CONFIG_PATH, {})
        self.assertEqual(cfg["hiddenAgents"], ["hermes"])
        self.assertIn("fake", cfg["agents"])  # untouched

    def test_broken_config_warns_and_is_not_overwritten(self):
        with open(se.CONFIG_PATH, "w") as f:
            f.write("{bad")
        se._config_warned = False
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            cfg = se.config()
            se.config()
        self.assertEqual(cfg["agents"], {})
        self.assertEqual(err.getvalue().count("warning: ignoring " + se.CONFIG_PATH), 1)
        with self.assertRaises(SystemExit), mock.patch.object(sys, "stderr", io.StringIO()):
            se.main(["set", "notify", "off"])
        with open(se.CONFIG_PATH) as f:
            self.assertEqual(f.read(), "{bad")

    def test_set_values(self):
        se.main(["set", "notify", "off"])
        se.main(["set", "quiet-seconds", "1"])
        se.main(["set", "default-cwd", "--", TMP])
        cfg = se.load_json(se.CONFIG_PATH, {})
        self.assertEqual((cfg["notify"], cfg["quietSeconds"], cfg["defaultCwd"]), (False, 5, TMP))
        with self.assertRaises(SystemExit):
            se.main(["set", "default-cwd", "/does/not/exist"])


class NewAgents(unittest.TestCase):
    def test_muse_catalog(self):
        path = os.path.join(TMP, "muse-catalog.json")
        se.write_json(path, {"rows": [
            {"model_id": "muse-spark-1.3", "display_label": "Muse Spark 1.3", "visibility": "visible",
             "reasoning_effort_variants": [{"tier": "high"}, {"tier": "low"}, {"tier": "max"}]},
            {"model_id": "hidden-one", "visibility": "hidden"}]})
        a = {"modelsFile": path, "modelsFormat": "muse", "modelLabels": {}, "modelEfforts": {}, "efforts": [], "effortArgs": ["x"]}
        se.read_models_file(a)
        self.assertEqual(a["models"], ["", "muse-spark-1.3"])
        self.assertEqual(se.efforts_for(a, "muse-spark-1.3"), ["low", "high", "max"])

    def test_grok_bullet_list(self):
        lister = os.path.join(TMP, "fake-grok")
        with open(lister, "w") as f:
            f.write('#!/bin/sh\nprintf "Default model: g-2\\n\\nAvailable models:\\n  * g-2 (default)\\n  - g-1\\n"\n')
        os.chmod(lister, 0o755)
        models = se.fetch_models({"id": "grok-test", "path": lister, "modelsCommand": [], "modelsParse": "bullets"})
        self.assertEqual([m["id"] for m in models], ["g-2", "g-1"])

    def test_hermes_runs_chat(self):
        argv, typed = se.build_command(make_task(agent="hermes", model="x"), se.agent_by_id("hermes"))
        self.assertEqual(argv[1:], ["chat", "--model=x"])
        self.assertEqual(typed, "fix it")


class Privacy(unittest.TestCase):
    def test_state_is_private(self):
        make_task(tid="aaa111")
        se.update_task("aaa111", detail="x")
        for path in (se.STATE_DIR, se.TASKS_DIR):
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o700, path)
        for path in (se.task_path("aaa111"), se.REV_PATH, se.task_path("aaa111") + ".lock"):
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600, path)

    def test_older_state_is_tightened(self):
        make_task(tid="bbb222")
        os.chmod(se.task_path("bbb222"), 0o644)
        os.chmod(se.TASKS_DIR, 0o755)
        se.secure_existing_state()
        self.assertEqual(os.stat(se.task_path("bbb222")).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(se.TASKS_DIR).st_mode & 0o777, 0o700)

    def test_menus_block_typing(self):
        for screen in ("❯ 1. Yes\n  2. No\n Enter to confirm · Esc to cancel",
                       "› 1. Review hooks\n  enter confirm · esc skip",
                       "↑/↓ to navigate · enter to select · esc to cancel",
                       "Do you want to proceed?"):
            self.assertNotEqual(se.blocking_question(screen), "", screen)
        self.assertEqual(se.blocking_question("› Ask Codex to do anything\n  ? for shortcuts"), "")


class Clear(unittest.TestCase):
    def clear(self, *extra):
        out = io.StringIO()
        old, sys.stdout = sys.stdout, out
        try:
            se.main(["clear", "--json", *extra])
        finally:
            sys.stdout = old
        return json.loads(out.getvalue())

    def setUp(self):
        # Done and active tasks have live terminals (a done agent waits for
        # your next message); ended and stopped ones do not.
        self._live = se.live_sessions
        self.alive = {"se-c00001": False, "se-c00004": False, "se-c00006": False, "se-c00007": False}
        se.live_sessions = lambda: dict(self.alive)
        for t in se.all_tasks():
            os.remove(se.task_path(t["id"]))
        make_task(tid="c00001", status="ready", unseen=False)    # done, checked
        make_task(tid="c00002", status="exited", unseen=False)   # ended, checked
        make_task(tid="c00003", status="stopped", unseen=False)  # stopped
        make_task(tid="c00004", status="ready", unseen=True)     # done, not looked at
        make_task(tid="c00005", status="exited", unseen=True)    # ended, not looked at
        make_task(tid="c00006", status="running")
        make_task(tid="c00007", status="needs-you", unseen=True)

    def tearDown(self):
        se.live_sessions = self._live

    def ids(self):
        return sorted(t["id"] for t in se.all_tasks())

    def test_a_vanished_terminal_counts_as_unchecked(self):
        del self.alive["se-c00006"]   # c00006's terminal is gone (a reboot, say)
        self.assertEqual(self.clear(), {"removed": 3, "kept": 3})
        self.assertIn("c00006", self.ids())

    def test_default_keeps_unchecked_and_active(self):
        self.assertEqual(self.clear(), {"removed": 3, "kept": 2})
        self.assertEqual(self.ids(), ["c00004", "c00005", "c00006", "c00007"])

    def test_include_unchecked_still_keeps_active(self):
        self.assertEqual(self.clear("--include-unchecked"), {"removed": 5, "kept": 0})
        self.assertEqual(self.ids(), ["c00006", "c00007"])

    def test_opening_or_marking_seen_makes_it_clearable(self):
        se.main(["seen", "c00004"])
        self.assertEqual(self.clear(), {"removed": 4, "kept": 1})


class Dirs(unittest.TestCase):
    def dirs(self, text):
        out = io.StringIO()
        old, sys.stdout = sys.stdout, out
        try:
            se.main(["dirs", "--", text])
        finally:
            sys.stdout = old
        return json.loads(out.getvalue())

    def test_completion(self):
        root = os.path.join(TMP, "proj")
        for d in ("alpha", "alpine", "beta", ".hidden", "zalp"):
            os.makedirs(os.path.join(root, d), exist_ok=True)
        os.makedirs(os.path.join(root, "alpha", ".git"), exist_ok=True)
        open(os.path.join(root, "alpaca.txt"), "w").close()
        names = [e["name"] for e in self.dirs(root + "/")["entries"]]
        self.assertEqual(names, ["alpha", "alpine", "beta", "zalp"])  # folders only, no dot-folders
        got = self.dirs(root + "/alp")["entries"]
        self.assertEqual([e["name"] for e in got], ["alpha", "alpine", "zalp"])  # prefix first, then contains
        self.assertTrue(got[0]["git"])
        self.assertEqual([e["name"] for e in self.dirs(root + "/.h")["entries"]], [".hidden"])
        self.assertFalse(self.dirs("/does/not/exist/x")["exists"])

    def test_dash_path_is_a_path(self):
        self.assertEqual(self.dirs("-rf")["entries"], [])


class State(unittest.TestCase):
    def test_deleted_remembered_folder_falls_back_to_default(self):
        se.write_json(se.PREFS_PATH, {"agent": "claude", "model": "", "cwd": "/does/not/exist"})
        out = io.StringIO()
        old, sys.stdout = sys.stdout, out
        try:
            se.main(["state"])
        finally:
            sys.stdout = old
        self.assertEqual(json.loads(out.getvalue())["prefs"]["cwd"], os.path.expanduser("~"))


def mcp_call(name, args=None, client="Grok Bot"):
    reply = se.mcp_handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": name, "arguments": args or {}}}, {"client": client})
    result = reply["result"]
    return json.loads(result["content"][0]["text"]), result["isError"]


def make_repo(path, url):
    os.makedirs(os.path.join(path, ".git"), exist_ok=True)
    with open(os.path.join(path, ".git", "config"), "w") as f:
        f.write(f'[remote "origin"]\n\turl = {url}\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n')


class About(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            return f.read()

    def test_facts_match_the_repo(self):
        manifest = json.loads(self.read("manifest.json"))
        license_text = self.read("LICENSE")
        self.assertEqual(se.VERSION, manifest["version"])
        self.assertEqual(manifest["author"], "Nine Point Labs")
        self.assertEqual(se.ABOUT["name"], manifest["name"])
        self.assertTrue(license_text.startswith(se.ABOUT["license"]))
        self.assertIn(se.ABOUT["copyright"], license_text)
        self.assertEqual(se.ABOUT["organization"], "Nine Point Labs")
        self.assertEqual(se.ABOUT["supportEmail"], "help@ninepointlabs.com")
        self.assertEqual(os.path.realpath(se.LICENSE_PATH), os.path.realpath(os.path.join(ROOT, "LICENSE")))
        for name in ("LICENSE", "manifest.json", "README.md", "BarWidget.qml", "Panel.qml", "bin/speakeasy"):
            self.assertNotIn("Ninepoint", self.read(name), name)

    def test_about_command(self):
        r = subprocess.run([sys.executable, CLI, "about"], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        for fact in ("Speakeasy " + se.VERSION, "Nine Point Labs", se.ABOUT["created"], "MIT License",
                     se.LICENSE_PATH, "help@ninepointlabs.com", "Python ", "no telemetry"):
            self.assertIn(fact, r.stdout)
        r = subprocess.run([sys.executable, CLI, "about", "--json"], capture_output=True, text=True, timeout=30)
        facts = json.loads(r.stdout)
        self.assertEqual((facts["version"], facts["privacy"], facts["licensePath"]), (se.VERSION, se.PRIVACY, se.LICENSE_PATH))
        self.assertEqual(facts["python"], "%d.%d.%d" % sys.version_info[:3])

    def test_privacy_names_every_network_host(self):
        """Adding a network host or a networking module to the code must come
        with naming it in the privacy statement (PRIVACY in bin/speakeasy)."""
        code = {name: self.read(name) for name in ("bin/speakeasy", "Panel.qml", "BarWidget.qml", "install.sh")}
        # The one URL in the code is an example in the MCP tool description; it is never fetched.
        code["bin/speakeasy"] = code["bin/speakeasy"].replace("https://github.com/ninepointlabs/speakeasy'", "'")
        for name, text in code.items():
            for host in re.findall(r"[a-z][a-z0-9+.-]*://(?:[^/@\s\"']+@)?([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)", text):
                self.assertIn(host, se.PRIVACY, f"{name} names {host}")
        networking = re.findall(r"^\s*(?:import|from)\s+(socket|ssl|urllib|http|requests|httpx|aiohttp|ftplib|smtplib|xmlrpc|websocket)",
                                code["bin/speakeasy"], re.M)
        # urllib is there for webhooks the user adds; PRIVACY names that exception.
        self.assertTrue(set(networking) <= {"urllib"}, "bin/speakeasy now imports a network module; update PRIVACY")
        self.assertIn("webhook you add yourself", se.PRIVACY)
        webhook = code["bin/speakeasy"].split("def deliver_webhook(")[1].split("\ndef ")[0]
        self.assertEqual(len(re.findall(r"^\s*import urllib", webhook, re.M)), len(networking),
                         "urllib is imported outside deliver_webhook")
        for qml in ("Panel.qml", "BarWidget.qml"):
            for api in ("XMLHttpRequest", "WebSocket", "NetworkRequest"):
                self.assertNotIn(api, code[qml], f"{qml} uses {api}; update PRIVACY")
        self.assertIn("no network connections of its own", se.PRIVACY)
        self.assertIn("own vendors", se.PRIVACY)
        self.assertIn("~/.local/state/speakeasy/", se.PRIVACY)

    def test_panel_reads_the_cli_facts_and_the_manifest_version(self):
        qml = self.read("Panel.qml")
        self.assertIn('command: [root.cli, "about", "--json"]', qml)
        self.assertIn('root.pluginDir + "/manifest.json"', qml)
        self.assertIn("function about(): void", self.read("BarWidget.qml"))


class Mcp(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(dir=TMP)
        self.cfg_path = os.path.join(TMP, "config", "speakeasy", "config.json")
        with open(self.cfg_path) as f:
            self.saved = f.read()
        cfg = json.loads(self.saved)
        cfg["repoRoots"] = [self.root]
        with open(self.cfg_path, "w") as f:
            json.dump(cfg, f)

    def tearDown(self):
        with open(self.cfg_path, "w") as f:
            f.write(self.saved)

    def test_stdio_handshake_and_tools(self):
        lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
                  "params": {"protocolVersion": "2025-03-26", "clientInfo": {"name": "Grok Bot"}, "capabilities": {}}},
                 {"jsonrpc": "2.0", "method": "notifications/initialized"},
                 {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                 {"jsonrpc": "2.0", "id": 3, "method": "nope"}]
        r = subprocess.run([sys.executable, CLI, "mcp"], input="\n".join(json.dumps(x) for x in lines) + "\nnot json\n",
                           text=True, capture_output=True, timeout=30)
        replies = [json.loads(x) for x in r.stdout.splitlines()]
        self.assertEqual([x["id"] for x in replies], [1, 2, 3, None])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual({t["name"] for t in replies[1]["result"]["tools"]},
                         {"list_agents", "find_repo", "create_task", "list_tasks", "events"})
        self.assertEqual(replies[2]["error"]["code"], -32601)
        self.assertEqual(replies[3]["error"]["code"], -32700)

    def test_create_task_takes_no_agent_arguments(self):
        schema = next(t for t in se.MCP_TOOLS if t["name"] == "create_task")["inputSchema"]
        self.assertFalse(schema["additionalProperties"])
        self.assertNotIn("args", schema["properties"])

    def test_repo_slugs(self):
        for url in ("https://github.com/Owner/Repo.git", "git@github.com:owner/repo.git",
                    "ssh://git@github.com/owner/repo", "owner/repo", "https://u:tok@github.com/owner/repo/"):
            self.assertEqual(se.repo_slug(url), "owner/repo", url)
        self.assertEqual(se.repo_slug("repo"), "repo")

    def test_find_repo_by_remote_or_name_and_hides_credentials(self):
        make_repo(os.path.join(self.root, "app"), "https://x-access-token:SECRET@github.com/acme/app.git")
        make_repo(os.path.join(self.root, "work", "site"), "git@github.com:acme/website.git")
        os.makedirs(os.path.join(self.root, "plain"))
        found, err = mcp_call("find_repo", {"repo": "https://github.com/acme/app"})
        self.assertFalse(err)
        self.assertEqual([m["path"] for m in found["matches"]], [os.path.join(self.root, "app")])
        self.assertNotIn("SECRET", json.dumps(found))
        found, _ = mcp_call("find_repo", {"repo": "acme/website"})
        self.assertEqual([m["path"] for m in found["matches"]], [os.path.join(self.root, "work", "site")])
        found, _ = mcp_call("find_repo", {"repo": "website"})
        self.assertEqual(len(found["matches"]), 1)
        found, _ = mcp_call("find_repo", {"repo": "other/app"})
        self.assertEqual(found["matches"], [])

    def test_create_task_refuses_bad_choices(self):
        base = {"title": "Fix CI", "description": "CI is red", "agent": "fake"}
        out, err = mcp_call("create_task", dict(base, model="huge"))
        self.assertTrue(err)
        self.assertIn("does not list model", out["error"])
        out, err = mcp_call("create_task", dict(base, repo="acme/missing"))
        self.assertTrue(err)
        self.assertIn("not checked out", out["error"])
        make_repo(os.path.join(self.root, "a"), "git@github.com:acme/dup.git")
        make_repo(os.path.join(self.root, "b"), "git@github.com:acme/dup.git")
        out, err = mcp_call("create_task", dict(base, repo="acme/dup"))
        self.assertIn("several places", out["error"])
        out, err = mcp_call("create_task", dict(base, description=""))
        self.assertIn("required", out["error"])
        out, err = mcp_call("create_task", dict(base, agent="nope"))
        self.assertIn("unknown agent", out["error"])
        se.main(["agents", "--hide", "fake"])
        try:
            out, err = mcp_call("create_task", base)
            self.assertIn("hidden", out["error"])
            agents, _ = mcp_call("list_agents")
            self.assertNotIn("fake", [a["id"] for a in agents["agents"]])
        finally:
            se.main(["agents", "--show", "fake"])


TRICKY_TITLES = ['Fix "login" #1; then $HOME', "-starts with a dash", "two\nlines",
                 "#{session_name} #[bold] ~ \\ 'single' {braces}"]


class Recorder:
    """Stands in for subprocess.run and subprocess.Popen, keeping every argv
    and whatever was sent on stdin."""

    def __init__(self, run_stdout="", monitor_lines=()):
        self.calls, self.run_stdout, self.monitor_lines = [], run_stdout, monitor_lines

    def run(self, argv, **kw):
        self.calls.append((list(argv), kw.get("input") or ""))
        return subprocess.CompletedProcess(argv, 0, self.run_stdout, "")

    def popen(self, argv, **kw):
        self.calls.append((list(argv), ""))
        proc = mock.MagicMock()
        proc.stdout = iter(self.monitor_lines)
        return proc

    def patch(self):
        return mock.patch.multiple(se.subprocess, run=self.run, Popen=self.popen)

    def argv_text(self):
        return "\n".join(" ".join(argv) for argv, _ in self.calls)

    def stdin_text(self):
        return "\n".join(stdin for _, stdin in self.calls)


class ArgvPrivacy(unittest.TestCase):
    """Process arguments are readable by every local user (/proc/<pid>/cmdline),
    so no subprocess Speakeasy starts may carry a task's title or prompt."""

    def test_start_task_and_rename_keep_title_and_prompt_off_argv(self):
        rec = Recorder()
        with rec.patch():
            task = se.start_task(se.config(), "fake", "", "", "SECRET-TITLE-1 #x", "SECRET-PROMPT-1", TMP)
            old = sys.stdin
            sys.stdin = io.StringIO("SECRET-TITLE-2\n")
            try:
                se.main(["rename", task["id"], "-"])
            finally:
                sys.stdin = old
        self.assertTrue(rec.calls)
        argv = rec.argv_text()
        for secret in ("SECRET-TITLE", "SECRET-PROMPT"):
            self.assertNotIn(secret, argv)
        # The titles went to tmux on stdin instead.
        self.assertIn("@se_title \"SECRET-TITLE-1 ##x\"", rec.stdin_text())
        self.assertIn("@se_title \"SECRET-TITLE-2\"", rec.stdin_text())
        self.assertEqual(se.load_task(task["id"])["title"], "SECRET-TITLE-2")

    def test_tmux_quote_keeps_user_text_one_argument(self):
        self.assertEqual(se.tmux_quote('a"b\\c$d'), '"a\\"b\\\\c\\$d"')
        self.assertEqual(se.tmux_quote("x\ny;#"), '"x\\012y;#"')

    def notify_worker(self, rec, which):
        payload = {"title": "SECRET-TITLE needs you", "body": "SECRET-BODY", "urgency": "critical",
                   "generic": "A Speakeasy task needs you"}
        old = sys.stdin
        sys.stdin = io.StringIO(json.dumps(payload))
        try:
            with rec.patch(), mock.patch.object(se, "notify_gio", return_value=None), \
                    mock.patch.object(se.shutil, "which", lambda name: name in which and "/usr/bin/" + name), \
                    mock.patch.object(se.time, "sleep"):
                se.main(["_notify", "abc123"])
        finally:
            sys.stdin = old

    def test_gdbus_fallback_gets_no_task_text(self):
        rec = Recorder(run_stdout="(uint32 7,)\n",
                       monitor_lines=["/org/freedesktop/Notifications: org.freedesktop.Notifications.NotificationClosed (uint32 7, uint32 2)\n"])
        self.notify_worker(rec, ("gdbus",))
        self.assertEqual(rec.calls[1][0][:2], ["gdbus", "call"])
        self.assertIn('"A Speakeasy task needs you"', rec.calls[1][0])
        self.assertNotIn("SECRET", rec.argv_text())

    def test_notify_send_fallback_gets_no_task_text(self):
        rec = Recorder()
        self.notify_worker(rec, ("notify-send",))
        self.assertEqual(rec.calls[0][0][0], "notify-send")
        self.assertEqual(rec.calls[0][0][-1], "A Speakeasy task needs you")
        self.assertNotIn("SECRET", rec.argv_text())

    def test_notify_sends_text_to_the_worker_on_stdin(self):
        rec = Recorder()
        with rec.patch(), mock.patch.object(se, "config", return_value={"notify": True}):
            se.notify(make_task(title="SECRET-TITLE"), "SECRET-TITLE is done", "SECRET-BODY")
        self.assertEqual(rec.calls[0][0][-2:], ["_notify", "abc123"])
        self.assertNotIn("SECRET", rec.argv_text())

    def test_every_notify_call_names_a_generic_title(self):
        with open(CLI) as f:
            code = f.read()
        calls = re.findall(r"notify\(task, f\"\{task\['title'\]\}[^\n]*\n?[^\n]*", code)
        self.assertTrue(calls)
        for call in calls:
            if "needs you" not in call.split(",")[1]:
                self.assertIn("generic=", call)


@unittest.skipUnless(shutil.which("tmux"), "needs tmux")
class Cli(unittest.TestCase):
    def test_help_hides_internal_commands(self):
        out = io.StringIO()
        with mock.patch.object(sys, "stdout", out), self.assertRaises(SystemExit):
            se.main(["--help"])
        text = out.getvalue()
        self.assertIn("send", text)
        for word in ("SUPPRESS", "hook", "_run", "_notify", "_deliver"):
            self.assertNotIn(word, text)

    def test_interactive_new_needs_a_terminal(self):
        err = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO("")), mock.patch.object(sys, "stderr", err), \
                self.assertRaises(SystemExit):
            se.main(["new", "-i"])
        self.assertIn("needs a terminal", err.getvalue())

    def test_send_waits_until_the_first_prompt_is_typed(self):
        tid = make_task("feed01")["id"]
        calls = []

        def sleep(_):
            # type_prompt in the task's terminal gets there in the meantime.
            calls.append("wait")
            se.update_task(tid, promptSent=True)

        with mock.patch.object(se, "live_sessions", return_value={se.session(tid): False}), \
                mock.patch.object(se, "capture", return_value="> "), \
                mock.patch.object(se.time, "sleep", sleep), \
                mock.patch.object(se, "paste", lambda t, text: calls.append(text)):
            se.main(["send", tid, "second", "line"])
            self.assertEqual(calls, ["wait", "second line"])
            # Once it has been typed, or while a question is up, no waiting.
            calls.clear()
            se.main(["send", tid, "more"])
            make_task("feed02")
            with mock.patch.object(se, "live_sessions", return_value={se.session("feed02"): False}), \
                    mock.patch.object(se, "capture", return_value="Do you trust this folder?"):
                se.main(["send", "feed02", "1"])
            self.assertEqual(calls, ["more", "1"])


class EndToEnd(unittest.TestCase):
    def run_cli(self, *args, stdin=None):
        env = dict(os.environ, PATH=os.environ["PATH"])
        # The subprocess must use the same private socket as this test.
        code = "import importlib.machinery,sys;" \
               f"m=importlib.machinery.SourceFileLoader('se',{CLI!r}).load_module();" \
               f"m.SOCKET={se.SOCKET!r};sys.argv=['speakeasy']+{list(args)!r};m.main()"
        return subprocess.run([sys.executable, "-c", code], text=True, capture_output=True, env=env, input=stdin)

    def tearDown(self):
        subprocess.run(["tmux", "-L", se.SOCKET, "kill-server"], capture_output=True)

    def test_fake_agent_runs_hidden_and_exit_is_recorded(self):
        r = self.run_cli("new", "--json", "-a", "fake", "-m", "big", "-t", "Hidden", "-p", "do the thing", "-C", TMP)
        self.assertEqual(r.returncode, 0, r.stderr)
        tid = json.loads(r.stdout)["id"]
        # The wrapper runs the agent under the tmux session created with the
        # real socket name baked into the command, so check via task state.
        for _ in range(40):
            t = se.load_task(tid)
            if t["status"] == "exited":
                break
            time.sleep(0.25)
        self.assertEqual(t["status"], "exited")
        self.assertEqual(t["exitCode"], 3)
        self.assertTrue(t["unseen"])

    def test_unknown_agent_and_missing_folder_fail_cleanly(self):
        r = self.run_cli("new", "-a", "nope", "-t", "x")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unknown agent", r.stderr)
        r = self.run_cli("new", "-a", "fake", "-t", "x", "-C", "/does/not/exist")
        self.assertIn("folder does not exist", r.stderr)
        r = self.run_cli("new", "-a", "fake", "-t", "x", "-e", "high", "-C", TMP)
        self.assertIn("does not take effort", r.stderr)


    def test_mcp_task_starts_in_repo_and_keeps_picker_choices(self):
        root = tempfile.mkdtemp(dir=TMP)
        make_repo(os.path.join(root, "app"), "https://github.com/acme/e2e-app.git")
        cfg_path = os.path.join(TMP, "config", "speakeasy", "config.json")
        with open(cfg_path) as f:
            saved = f.read()
        with open(cfg_path, "w") as f:
            json.dump(dict(json.loads(saved), repoRoots=[root]), f)
        se.write_json(se.PREFS_PATH, {"agent": "claude", "model": "opus", "effort": "high", "cwd": TMP})
        try:
            out, err = mcp_call("create_task", {"title": "Fix CI", "description": "CI is red on main",
                                                "agent": "fake", "model": "big", "repo": "acme/e2e-app"})
        finally:
            with open(cfg_path, "w") as f:
                f.write(saved)
        self.assertFalse(err, out)
        task = se.load_task(out["id"])
        self.assertEqual(task["cwd"], os.path.join(root, "app"))
        self.assertEqual(task["origin"], "Grok Bot")
        self.assertEqual((task["model"], task["args"]), ("big", []))
        prefs = se.load_json(se.PREFS_PATH, {})
        self.assertEqual((prefs["agent"], prefs["model"], prefs["cwd"]), ("claude", "opus", TMP))
        self.assertEqual(prefs["recentCwds"][0], os.path.join(root, "app"))
        listed, _ = mcp_call("list_tasks")
        self.assertIn(out["id"], [t["id"] for t in listed["tasks"]])

    def test_tricky_titles_reach_tmux_intact(self):
        def shown(tid):
            fmt = ["tmux", "-L", se.SOCKET, "display-message", "-p", "-t", se.session(tid)]
            raw = subprocess.run(["tmux", "-L", se.SOCKET, "show-options", "-v", "-t", se.session(tid), "@se_title"],
                                 capture_output=True, text=True).stdout[:-1]
            # E: expands the value as a format, as the status line does. tmux
            # leaves "##[" for its style parser, which draws it as a plain "#[".
            rendered = subprocess.run(fmt + ["#{E:@se_title}"], capture_output=True, text=True).stdout[:-1]
            return raw, rendered.replace("##[", "#[")

        for title in TRICKY_TITLES:
            r = self.run_cli("new", "--json", "--stdin-json", "--agent=fake", f"--cwd={TMP}",
                             stdin=json.dumps({"title": title, "prompt": "p"}) + "\n")
            self.assertEqual(r.returncode, 0, r.stderr)
            tid = json.loads(r.stdout)["id"]
            self.assertEqual(shown(tid), (title.replace("#", "##"), title), title)
        renamed = "Renamed; \"#2\"\n$x"
        r = self.run_cli("rename", tid, "-", stdin=renamed)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(shown(tid), (renamed.replace("#", "##"), renamed))

    def test_panel_sends_title_and_prompt_on_stdin(self):
        payload = json.dumps({"title": "-Secret title", "prompt": "secret\nprompt"}) + "\n"
        r = self.run_cli("new", "--json", "--stdin-json", "--agent=fake", f"--cwd={TMP}", stdin=payload)
        self.assertEqual(r.returncode, 0, r.stderr)
        t = json.loads(r.stdout)
        self.assertEqual((t["title"], t["prompt"]), ("-Secret title", "secret\nprompt"))
        r = self.run_cli("new", "--stdin-json", "--agent=fake", stdin="not json\n")
        self.assertIn("one line of JSON", r.stderr)
        # The panel's own command line carries neither.
        with open(os.path.join(ROOT, "Panel.qml")) as f:
            qml = f.read()
        self.assertNotIn('"--title=" + title', qml)
        self.assertNotIn('"--prompt=" + prompt', qml)

GIT_ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")


def git_repo(files=None):
    """A real temporary repository with one commit of `files` {name: text}."""
    path = tempfile.mkdtemp(dir=TMP)
    subprocess.run(["git", "init", "-q", path], check=True, env=GIT_ENV)
    for name, text in (files or {"a.txt": "one\ntwo\nthree\n"}).items():
        write(os.path.join(path, name), text)
    subprocess.run(["git", "-C", path, "add", "-A"], check=True, env=GIT_ENV)
    subprocess.run(["git", "-C", path, "commit", "-q", "-m", "start"], check=True, env=GIT_ENV)
    return path


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def not_a_repo():
    path = tempfile.mkdtemp(dir=TMP)
    # Keep git from finding a repository above the temp folder.
    os.environ["GIT_CEILING_DIRECTORIES"] = os.path.dirname(path)
    return path


def quiet_tmux(*args, **kw):
    return subprocess.CompletedProcess(args, 0, "", "")


class Guard(unittest.TestCase):
    def setUp(self):
        self.saved = se.load_json(se.CONFIG_PATH, {})
        self.keys = []
        tmux = mock.patch.object(se, "tmux", side_effect=self.fake_tmux)
        tmux.start()
        self.addCleanup(tmux.stop)

    def tearDown(self):
        se.write_json(se.CONFIG_PATH, self.saved)
        os.environ.pop("GIT_CEILING_DIRECTORIES", None)

    def fake_tmux(self, *args, **kw):
        if args and args[0] == "send-keys":
            self.keys.append(args[-1])
        return quiet_tmux(*args)

    def new(self, *args, stdin=None):
        out = io.StringIO()
        old = sys.stdin
        sys.stdin = io.StringIO(stdin or "")
        try:
            with mock.patch.object(sys, "stdout", out):
                se.main(["new", "--json", "-a", "fake"] + list(args))
        finally:
            sys.stdin = old
        return json.loads(out.getvalue())

    # options and storage

    def test_flags_are_stored_with_a_baseline(self):
        repo = git_repo()
        head = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        t = self.new("-t", "x", "-C", repo, "--max-files", "3", "--max-lines", "40")
        self.assertEqual(t["limits"], {"files": 3, "lines": 40})
        self.assertEqual((t["gitRoot"], t["baseCommit"]), (os.path.realpath(repo), head))
        # A folder inside the repo measures the whole repo.
        os.makedirs(os.path.join(repo, "sub"))
        t = self.new("-t", "x", "-C", os.path.join(repo, "sub"), "--max-files", "1")
        self.assertEqual(t["gitRoot"], os.path.realpath(repo))
        listed = {x["id"]: x for x in json.loads(self.capture(["ls", "--json"]))}
        self.assertEqual(listed[t["id"]]["limits"], {"files": 1, "lines": 0})

    def test_stdin_json_and_bad_values(self):
        repo = git_repo()
        t = self.new("--stdin-json", "-C", repo, stdin=json.dumps({"title": "x", "maxFiles": 2, "maxLines": 9}) + "\n")
        self.assertEqual(t["limits"], {"files": 2, "lines": 9})
        for bad in ("-1", "lots", "2.5"):
            with self.assertRaises(SystemExit), mock.patch.object(sys, "stderr", io.StringIO()):
                self.new("-t", "x", "-C", repo, "--max-files", bad)

    def test_config_defaults_and_per_task_override(self):
        repo = git_repo()
        self.assertEqual(self.new("-t", "x", "-C", repo)["limits"], {"files": 0, "lines": 0})  # off by default
        with mock.patch.object(sys, "stdout", io.StringIO()):
            se.main(["set", "max-files", "15"])
            se.main(["set", "max-lines", "400"])
        cfg = se.load_json(se.CONFIG_PATH, {})
        self.assertEqual((cfg["maxFiles"], cfg["maxLines"]), (15, 400))
        self.assertEqual(self.new("-t", "x", "-C", repo)["limits"], {"files": 15, "lines": 400})
        self.assertEqual(self.new("-t", "x", "-C", repo, "--max-files", "0")["limits"], {"files": 0, "lines": 400})
        self.assertEqual(self.new("-t", "x", "-C", repo, "--max-lines", "50")["limits"], {"files": 15, "lines": 50})
        with self.assertRaises(SystemExit), mock.patch.object(sys, "stderr", io.StringIO()):
            se.main(["set", "max-files", "-3"])

    def test_mcp_can_only_tighten(self):
        repo = git_repo()
        se.write_json(se.CONFIG_PATH, dict(self.saved, maxFiles=10))
        out, err = mcp_call("create_task", {"title": "x", "description": "y", "agent": "fake", "cwd": repo,
                                            "max_files": 50, "max_lines": 30})
        self.assertFalse(err, out)
        self.assertEqual(se.load_task(out["id"])["limits"], {"files": 10, "lines": 30})
        out, err = mcp_call("create_task", {"title": "x", "description": "y", "agent": "fake", "cwd": repo,
                                            "max_files": 4})
        self.assertEqual(se.load_task(out["id"])["limits"], {"files": 4, "lines": 0})

    # measuring

    def test_measure_tracked_untracked_and_committed(self):
        repo = git_repo({"a.txt": "one\ntwo\nthree\n", ".gitignore": "build/\n"})
        root, base = se.git_baseline(repo)
        self.assertEqual(se.measure_change(root, base), (0, 0))
        write(os.path.join(repo, "a.txt"), "one\nTWO\nthree\n")        # 1 added, 1 deleted
        self.assertEqual(se.measure_change(root, base), (1, 2))
        write(os.path.join(repo, "new.py"), "x = 1\ny = 2\nz = 3")    # untracked, no final newline
        write(os.path.join(repo, "build", "out.txt"), "ignored\n" * 50)
        self.assertEqual(se.measure_change(root, base), (2, 5))
        subprocess.run(["git", "-C", repo, "add", "-A"], check=True, env=GIT_ENV)
        subprocess.run(["git", "-C", repo, "commit", "-q", "-m", "work"], check=True, env=GIT_ENV)
        # Committing during the task does not hide the change.
        self.assertEqual(se.measure_change(root, base), (2, 5))
        write(os.path.join(repo, "c.txt"), "c\n")
        os.remove(os.path.join(repo, "a.txt"))                         # 3 deleted lines (was committed as changed)
        self.assertEqual(se.measure_change(root, base), (3, 3 + 3 + 1))

    def test_repo_without_commits_counts_everything(self):
        repo = tempfile.mkdtemp(dir=TMP)
        subprocess.run(["git", "init", "-q", repo], check=True, env=GIT_ENV)
        root, base = se.git_baseline(repo)
        self.assertEqual(base, se.EMPTY_TREE)
        write(os.path.join(repo, "a.txt"), "1\n2\n")
        self.assertEqual(se.measure_change(root, base), (1, 2))

    # tripping

    def limited_task(self, tid, agent="claude", **limits):
        repo = git_repo()
        root, base = se.git_baseline(repo)
        make_task(tid, agent=agent, cwd=repo, gitRoot=root, baseCommit=base, limits=limits)
        for i in range(3):
            write(os.path.join(repo, f"f{i}.txt"), "x\n" * 10)
        return repo

    def test_trip_fires_once_and_holds(self):
        self.limited_task("bad001", files=2, lines=0)
        t = hook("bad001", "PostToolUse", {"tool_name": "Write"})
        self.assertEqual(t["status"], "needs-you")
        self.assertEqual(t["detail"], "Stopped: 3 files / 30 lines changed (limit 2 / off)")
        self.assertTrue(t["limitTripped"] and t["limitHold"])
        self.assertEqual(self.keys, ["Escape"])
        # More tool calls finishing, and the turn ending, neither re-interrupt
        # nor hide the stop.
        hook("bad001", "PostToolUse", {"tool_name": "Write"})
        t = hook("bad001", "Stop", {"last_assistant_message": "All done"})
        self.assertEqual((t["status"], self.keys), ("needs-you", ["Escape"]))
        self.assertIsNone(se.check_limits("bad001", force=True))
        # You answer: it runs again, and stays untripped-off until limits change.
        t = hook("bad001", "UserPromptSubmit")
        self.assertEqual((t["status"], t["limitHold"], t["limitTripped"]), ("running", False, True))
        t = hook("bad001", "Stop", {"last_assistant_message": "All done"})
        self.assertEqual(t["status"], "ready")
        self.assertEqual(self.keys, ["Escape"])

    def test_under_the_limit_nothing_happens(self):
        self.limited_task("c0ffee", files=5, lines=100)
        t = hook("c0ffee", "PostToolUse", {"tool_name": "Write"})
        self.assertEqual(t["status"], "running")
        self.assertEqual(t["changed"], {"files": 3, "lines": 30})
        self.assertEqual(self.keys, [])

    def test_lines_limit_and_stop_trips_without_interrupt(self):
        self.limited_task("bad002", files=0, lines=20)
        t = hook("bad002", "Stop", {"last_assistant_message": "Wrote them"})
        self.assertEqual(t["status"], "needs-you")
        self.assertIn("(limit off / 20)", t["detail"])
        self.assertEqual(self.keys, [])  # the turn was over already

    def test_checks_are_throttled_by_their_cost_and_skip_read_only_tools(self):
        repo = self.limited_task("7a7a01", files=5)
        hook("7a7a01", "PostToolUse", {"tool_name": "Write"})
        for i in range(3, 8):
            write(os.path.join(repo, f"f{i}.txt"), "x\n")
        self.assertEqual(hook("7a7a01", "PostToolUse", {"tool_name": "Read"})["status"], "running")
        # A slow repository (1 s per measurement) waits the 5 s maximum.
        with open(se.guard_stamp("7a7a01"), "w") as f:
            f.write("1.0\n")
        self.assertEqual(hook("7a7a01", "PostToolUse", {"tool_name": "Edit"})["status"], "running")
        os.utime(se.guard_stamp("7a7a01"), (0, 0))
        self.assertEqual(hook("7a7a01", "PostToolUse", {"tool_name": "Edit"})["status"], "needs-you")

    def test_a_fast_repository_is_checked_after_every_edit(self):
        repo = self.limited_task("7a7a02", files=3)
        hook("7a7a02", "PostToolUse", {"tool_name": "Write"})
        write(os.path.join(repo, "one-more.txt"), "x\n")
        # A 5 ms measurement 0.2 s ago: 20 x 5 ms has passed, so it measures again.
        with open(se.guard_stamp("7a7a02"), "w") as f:
            f.write("0.005\n")
        os.utime(se.guard_stamp("7a7a02"), (time.time() - 0.2,) * 2)
        self.assertEqual(hook("7a7a02", "PostToolUse", {"tool_name": "Write"})["status"], "needs-you")

    def test_limit_command_rearms_and_send_resumes(self):
        self.limited_task("11a001", agent="fake", files=2)
        se.check_limits("11a001", force=True)
        out = self.capture(["limit", "11a001", "--max-files", "5", "--max-lines", "100"])
        self.assertIn("limit 5 / 100", out)
        t = se.load_task("11a001")
        self.assertEqual((t["limits"], t["limitTripped"], t["status"]), ({"files": 5, "lines": 100}, False, "needs-you"))
        self.assertIn("send \"continue\"", t["detail"].lower())
        self.assertIn("already over", self.capture(["limit", "11a001", "--max-files", "1"]))
        self.capture(["limit", "11a001", "--off"])
        self.assertEqual(se.load_task("11a001")["limits"], {"files": 0, "lines": 0})
        with mock.patch.object(se, "live_sessions", return_value={se.session("11a001"): False}), \
                mock.patch.object(se, "paste"):
            se.main(["send", "11a001", "continue"])
        t = se.load_task("11a001")
        self.assertEqual((t["status"], t["limitHold"]), ("running", False))
        self.assertIsNone(se.check_limits("11a001", force=True))  # off now
        info = json.loads(self.capture(["limit", "11a001", "--json"]))
        self.assertEqual(info["changed"], {"files": 3, "lines": 30})

    def test_inactive_outside_git(self):
        folder = not_a_repo()
        t = self.new("-t", "x", "-C", folder, "--max-files", "1")
        self.assertNotIn("gitRoot", t)
        self.assertEqual(t["detail"], "Change-size guard is off for this task: not in a git repository.")
        write(os.path.join(folder, "a"), "1\n")
        write(os.path.join(folder, "b"), "1\n")
        self.assertIsNone(se.check_limits(t["id"], force=True))
        with self.assertRaises(SystemExit), mock.patch.object(sys, "stderr", io.StringIO()):
            se.main(["limit", t["id"], "--max-files", "3"])
        # Without limits there is nothing to say.
        self.assertEqual(self.new("-t", "x", "-C", folder)["detail"], "")

    def capture(self, argv):
        out = io.StringIO()
        with mock.patch.object(sys, "stdout", out):
            se.main(argv)
        return out.getvalue()


class GuardEndToEnd(unittest.TestCase):
    """A watched (hookless) agent that writes too many files is stopped by the poll loop."""

    def setUp(self):
        self.cfg_path = os.path.join(TMP, "config", "speakeasy", "config.json")
        with open(self.cfg_path) as f:
            self.saved = f.read()
        writer = os.path.join(TMP, "writer-agent")
        with open(writer, "w") as f:
            f.write('#!/bin/sh\nfor i in 1 2 3 4; do echo "line $i" > "w$i.txt"; done\necho wrote\nsleep 30\n')
        os.chmod(writer, 0o755)
        cfg = json.loads(self.saved)
        cfg["agents"]["writer"] = {"name": "Writer", "bin": writer, "prompt": "arg", "models": [""]}
        with open(self.cfg_path, "w") as f:
            json.dump(cfg, f)

    def tearDown(self):
        with open(self.cfg_path, "w") as f:
            f.write(self.saved)
        subprocess.run(["tmux", "-L", se.SOCKET, "kill-server"], capture_output=True)

    def test_writer_is_stopped(self):
        repo = git_repo()
        r = EndToEnd.run_cli(self, "new", "--json", "-a", "writer", "-t", "Writer", "-p", "go", "-C", repo,
                             "--max-files", "2")
        self.assertEqual(r.returncode, 0, r.stderr)
        tid = json.loads(r.stdout)["id"]
        for _ in range(40):
            t = se.load_task(tid)
            if t.get("limitTripped") or t["status"] in se.FINISHED:
                break
            time.sleep(0.25)
        self.assertEqual(t["status"], "needs-you")
        self.assertEqual(t["detail"], "Stopped: 4 files / 4 lines changed (limit 2 / off)")
        # The interrupt itself is checked in Guard: the wrapper inside tmux
        # talks to the real socket name, not this test's.


# ------------------------------------------------------------------ events --

SECRET = "whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw"


def task_events(tid, kind=None):
    return [e for e in se.read_events() if (e.get("task") or {}).get("id") == tid
            and (kind is None or e["event"] == kind)]


class Events(unittest.TestCase):
    def setUp(self):
        self.saved = se.load_json(se.CONFIG_PATH, {})
        self.dispatched = []
        patch = mock.patch.object(se, "dispatch", lambda ev, names: self.dispatched.append((ev["event"], names)))
        patch.start()
        self.addCleanup(patch.stop)
        tmux = mock.patch.object(se, "tmux", side_effect=quiet_tmux)
        tmux.start()
        self.addCleanup(tmux.stop)

    def tearDown(self):
        se.write_json(se.CONFIG_PATH, self.saved)
        os.environ.pop("SE_TEST_SECRET", None)

    def sinks(self, **sinks):
        cfg = dict(self.saved)
        cfg["sinks"] = sinks
        se.write_json(se.CONFIG_PATH, cfg)

    def cli(self, *args, stdin=""):
        out, err = io.StringIO(), io.StringIO()
        old = sys.stdin
        sys.stdin = io.StringIO(stdin)
        code = 0
        try:
            with mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
                se.main(list(args))
        except SystemExit as e:
            code = e.code
        finally:
            sys.stdin = old
        return code, out.getvalue(), err.getvalue()

    # shape and de-duplication

    def test_event_shape(self):
        repo = git_repo()
        subprocess.run(["git", "-C", repo, "checkout", "-q", "-b", "feature/x"], check=True, env=GIT_ENV)
        task = se.start_task(se.config(), "fake", "big", "", "Shape", "do it", repo)
        se.update_task(task["id"], status="needs-you", detail="Wants to run: ls", pendingAsk="run: ls",
                       needsReason="permission")
        started, needs = task_events(task["id"])
        self.assertEqual((started["event"], needs["event"]), ("task.started", "task.needs_you"))
        self.assertEqual(list(needs)[:7], ["v", "seq", "id", "event", "time", "reason", "task"])
        self.assertEqual(needs["v"], 1)
        self.assertEqual(needs["seq"], started["seq"] + 1)
        self.assertRegex(needs["id"], r"^evt_[0-9a-f]{16}$")
        self.assertIsNotNone(se.dt.datetime.fromisoformat(needs["time"]).tzinfo)
        self.assertEqual(needs["reason"], "permission")
        self.assertEqual(set(needs["task"]), set(se.EVENT_TASK_KEYS))
        self.assertEqual((needs["task"]["status"], needs["task"]["pendingAsk"], needs["task"]["model"]),
                         ("needs-you", "run: ls", "big"))
        self.assertEqual(needs["git"], {"branch": "feature/x"})
        self.assertNotIn("prompt", needs["task"])  # the description stays in the task record
        self.assertNotIn("screen_tail", needs)
        # A PR URL seen on the screen (or in the detail) rides along.
        se.remember_pr_url(task["id"], "opened https://github.com/acme/app/pull/42 ok")
        se.update_task(task["id"], status="ready")
        self.assertEqual(task_events(task["id"], "task.done")[0]["git"]["pr_url"], "https://github.com/acme/app/pull/42")
        outside = se.start_task(se.config(), "fake", "", "", "No git", "x", tempfile.mkdtemp(dir=TMP))
        os.environ["GIT_CEILING_DIRECTORIES"] = TMP
        self.assertNotIn("git", task_events(outside["id"])[0])

    def test_each_state_change_is_announced_once(self):
        tid = make_task("e00001", status="running")["id"]
        perm = {"notification_type": "permission_prompt", "message": "Claude needs your permission"}
        hook(tid, "Notification", perm)
        hook(tid, "Notification", perm)
        hook(tid, "Notification", {"notification_type": "idle_prompt", "message": "waiting"})
        hook(tid, "PostToolUse", {"tool_name": "Read"})
        hook(tid, "Stop", {"last_assistant_message": "All done"})
        hook(tid, "Stop", {"last_assistant_message": "All done again"})
        hook(tid, "UserPromptSubmit")
        hook(tid, "Stop", {"last_assistant_message": "Second turn"})
        kinds = [(e["event"], e["reason"]) for e in task_events(tid)]
        self.assertEqual(kinds, [("task.needs_you", "permission"), ("task.done", "turn_finished"),
                                 ("task.done", "turn_finished")])
        se.update_task(tid, status="exited", exitCode=3)
        se.update_task(tid, status="exited", exitCode=3)
        exited = task_events(tid, "task.exited")
        self.assertEqual(len(exited), 1)
        self.assertEqual((exited[0]["reason"], exited[0]["task"]["exitCode"]), ("exited", 3))

    def test_stop_is_an_exit_with_reason_stopped(self):
        t = make_task("e00002", status="running")
        se.stop_task(t)
        se.reconcile([se.load_task("e00002")])
        self.assertEqual([(e["event"], e["reason"]) for e in task_events("e00002")], [("task.exited", "stopped")])

    def test_limit_trip_is_one_event_that_needs_you_sinks_hear(self):
        self.sinks(nyou={"type": "command", "command": ["true"], "events": ["needs_you"], "default": True},
                   done={"type": "command", "command": ["true"], "events": ["done"], "default": True})
        tid = make_task("e00003", status="running")["id"]
        se.update_task(tid, status="needs-you", detail="Stopped", limitTripped=True, limitHold=True,
                       needsReason="limit_tripped")
        self.assertEqual([e["event"] for e in task_events(tid)], ["task.limit_tripped"])
        self.assertEqual(self.dispatched, [("task.limit_tripped", ["nyou"])])

    def test_trust_dialog_reason(self):
        self.assertEqual(se.blocking_reason("Asks whether to trust this folder."), "trust")
        self.assertEqual(se.blocking_reason("Waiting on a question."), "question")

    # filters and routing

    def test_filters(self):
        ev = {"event": "task.done", "task": {"agent": "codex"}}
        self.assertTrue(se.sink_wants({}, ev))  # default filter
        self.assertFalse(se.sink_wants({}, {"event": "task.started", "task": {}}))
        self.assertTrue(se.sink_wants({"events": ["started", "done"]}, ev))
        self.assertTrue(se.sink_wants({"events": "all"}, {"event": "task.started", "task": {}}))
        self.assertFalse(se.sink_wants({"events": ["needs_you"]}, ev))
        self.assertTrue(se.sink_wants({"events": ["done"], "agents": ["codex"]}, ev))
        self.assertFalse(se.sink_wants({"events": ["done"], "agents": ["claude"]}, ev))

    def test_report_to_routing(self):
        self.sinks(everyone={"type": "command", "command": ["true"], "default": True},
                   hermes={"type": "command", "command": ["true"]},
                   other={"type": "command", "command": ["true"]})
        code, _, err = self.cli("new", "-a", "fake", "-t", "x", "-p", "y", "-C", TMP, "--report-to", "nope")
        self.assertEqual(code, 1)
        self.assertIn("no sink named 'nope'", err)
        code, out, _ = self.cli("new", "--json", "-a", "fake", "-C", TMP, "--stdin-json",
                                stdin=json.dumps({"title": "Routed", "prompt": "p", "reportTo": ["hermes"]}) + "\n")
        task = json.loads(out)
        self.assertEqual(task["reportTo"], ["hermes"])
        self.dispatched.clear()
        se.update_task(task["id"], status="ready")
        self.assertEqual(self.dispatched, [("task.done", ["everyone", "hermes"])])
        self.assertEqual(task_events(task["id"], "task.done")[0]["task"]["reportTo"], ["hermes"])
        code, out, _ = self.cli("new", "--json", "-a", "fake", "-t", "Plain", "-p", "p", "-C", TMP)
        self.dispatched.clear()
        se.update_task(json.loads(out)["id"], status="ready")
        self.assertEqual(self.dispatched, [("task.done", ["everyone"])])

    def test_mcp_report_to_and_events_cursor(self):
        self.sinks(bot={"type": "command", "command": ["true"]})
        with self.assertRaises(se.TaskError):
            se.mcp_create_task({"title": "t", "description": "d", "agent": "fake", "cwd": TMP,
                                "report_to": ["missing"]}, "Bot")
        r = se.mcp_create_task({"title": "t", "description": "d", "agent": "fake", "cwd": TMP,
                                "report_to": ["bot"]}, "Bot")
        self.assertEqual(r["reportTo"], ["bot"])
        cursor = r["cursor"]
        se.update_task(r["id"], status="needs-you", needsReason="question")
        got = se.mcp_events({"since": cursor}, "Bot")
        self.assertEqual([e["event"] for e in got["events"]], ["task.needs_you"])
        self.assertEqual(se.mcp_events({"since": got["cursor"]}, "Bot")["events"], [])
        mine = se.mcp_events({"task": r["id"]}, "Bot")["events"]
        self.assertEqual([e["event"] for e in mine], ["task.started", "task.needs_you"])
        self.assertEqual(len(se.mcp_events({"limit": 1}, "Bot")["events"]), 1)
        self.assertTrue(se.mcp_events({"limit": 1}, "Bot")["more"])
        reply = se.mcp_handle({"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                               "params": {"name": "events", "arguments": {"since": -1}}}, {})
        self.assertTrue(reply["result"]["isError"])

    # delivery

    def test_command_sink_gets_the_event_on_stdin(self):
        out = os.path.join(tempfile.mkdtemp(dir=TMP), "got.json")
        sink = {"type": "command", "command": ["sh", "-c", 'cat > "$1"; echo "$SPEAKEASY_EVENT" >> "$1.env"', "sh", out]}
        tid = make_task("e00004", status="running")["id"]
        ev = se.emit(se.load_task(tid), "task.done", "turn_finished")
        self.assertEqual(se.deliver("cmd", sink, ev), "")
        with open(out) as f:
            self.assertEqual(json.load(f), ev)
        with open(out + ".env") as f:
            self.assertEqual(f.read().strip(), "task.done")
        # Screen lines only when asked for.
        with mock.patch.object(se, "capture", return_value="one\n\n two\nthree\n"):
            se.deliver("cmd", dict(sink, includeScreen=2), ev)
        with open(out) as f:
            self.assertEqual(json.load(f)["screen_tail"], " two\nthree")
        self.assertIn("status 4", se.deliver("cmd", {"type": "command", "command": ["sh", "-c", "exit 4"]}, ev))
        with mock.patch.object(se, "COMMAND_TIMEOUT", 0.3):
            self.assertIn("timed out", se.deliver("cmd", {"type": "command", "command": ["sleep", "5"]}, ev))
        self.assertIn("could not run", se.deliver("cmd", {"type": "command", "command": ["/nonexistent/x"]}, ev))

    def test_deliver_worker_logs_failures_by_sink_name(self):
        self.sinks(bad={"type": "command", "command": ["sh", "-c", "exit 2"]})
        ev = se.emit(make_task("e00005"), "task.done", "turn_finished")
        self.cli("_deliver", stdin=json.dumps({"event": ev, "sinks": ["bad"]}))
        fail = [e for e in se.read_events() if e["event"] == "sink.failed" and e.get("for") == ev["id"]]
        self.assertEqual(len(fail), 1)
        self.assertEqual((fail[0]["sink"], fail[0]["forEvent"], fail[0]["error"]), ("bad", "task.done", "exited with status 2"))
        # A failure is never delivered anywhere (no loops).
        self.assertEqual(se.matching_sinks({"sinks": {"x": {"default": True, "events": "all"}}}, fail[0]), [])

    def test_standard_webhooks_reference_vector(self):
        key, err = se.secret_key({"secretEnv": "SE_TEST_SECRET"})
        self.assertIsNone(key)
        self.assertIn("SE_TEST_SECRET", err)
        os.environ["SE_TEST_SECRET"] = SECRET
        key, err = se.secret_key({"secretEnv": "SE_TEST_SECRET"})
        self.assertEqual(err, "")
        self.assertEqual(se.webhook_signature(key, "msg_p5jXN8AQM9LWM0D4loKWxJek", 1614265330, '{"test": 2432232314}'),
                         "v1,g0hM9SsE+OTPJTGt/tmIKtSyZlE3uFJELVlNIOLJ1OE=")

    def test_webhook_signed_post_with_retries(self):
        server, got = webhook_server(statuses=[500, 200])
        path = os.path.join(tempfile.mkdtemp(dir=TMP), "secret")
        with open(path, "w") as f:
            f.write(SECRET + "\n")
        sink = {"type": "webhook", "url": f"http://127.0.0.1:{server.server_port}/hook?token=SECRETTOKEN",
                "secretFile": path}
        ev = se.emit(make_task("e00006"), "task.done", "turn_finished")
        sleeps = []
        self.assertEqual(se.deliver_webhook("hook", sink, json.dumps(ev), ev, sleep=sleeps.append), "")
        self.assertEqual(sleeps, [1])
        self.assertEqual(len(got), 2)
        headers, body = got[-1]
        self.assertEqual(json.loads(body), ev)
        self.assertEqual(headers["webhook-id"], ev["id"])
        verify_signature(self, headers, body)
        # A refusal is not retried; a dead receiver is, 3 times.
        server2, got2 = webhook_server(statuses=[403])
        sleeps.clear()
        err = se.deliver_webhook("hook", dict(sink, url=f"http://127.0.0.1:{server2.server_port}/"), "{}", ev,
                                 sleep=sleeps.append)
        self.assertEqual((err, sleeps), ("HTTP 403 after 1 attempt", []))
        server2.shutdown()
        server2.server_close()
        err = se.deliver_webhook("hook", dict(sink, url=f"http://127.0.0.1:{server2.server_port}/"), "{}", ev,
                                 sleep=sleeps.append)
        self.assertIn("after 4 attempts", err)
        self.assertEqual(sleeps, list(se.WEBHOOK_BACKOFF))
        server.shutdown()
        server.server_close()

    def test_secrets_never_reach_the_log_or_sink_ls(self):
        os.environ["SE_TEST_SECRET"] = SECRET
        code, out, err = self.cli("sink", "add", "hook", "--webhook", "http://user:PASSWORD@127.0.0.1:9/x?token=URLTOKEN",
                                  "--secret-env", "SE_TEST_SECRET", "--default")
        self.assertEqual(code, 0, err)
        code, _, err = self.cli("sink", "add", "bad", "--webhook", "https://x.invalid/", "--secret-env", SECRET)
        self.assertEqual(code, 1)  # a secret pasted where the variable name goes is refused, not stored
        ev = se.emit(make_task("e00007"), "task.done", "turn_finished")
        with mock.patch.object(se, "WEBHOOK_BACKOFF", ()):
            self.cli("_deliver", stdin=json.dumps({"event": ev, "sinks": ["hook"]}))
            code, out2, err2 = self.cli("sink", "test", "hook")
        self.assertEqual(code, 1)
        listing = self.cli("sink", "ls")[1] + self.cli("sink", "ls", "--json")[1]
        self.assertIn("SE_TEST_SECRET", listing)
        with open(se.EVENTS_PATH) as f:
            log = f.read()
        self.assertIn('"sink": "hook"', log)
        for text in (log, listing, out, err, out2, err2):
            for secret in (SECRET, SECRET[6:], "PASSWORD", "URLTOKEN"):
                self.assertNotIn(secret, text)
        self.assertEqual(se.load_json(se.CONFIG_PATH, {})["sinks"]["hook"]["secretEnv"], "SE_TEST_SECRET")

    def test_sink_commands(self):
        code, out, err = self.cli("sink", "add", "log", "--command", "sh -c 'cat >> /dev/null'",
                                  "--events", "needs_you,done", "--agents", "claude", "--include-screen", "5")
        self.assertEqual(code, 0, err)
        s = se.load_json(se.CONFIG_PATH, {})["sinks"]["log"]
        self.assertEqual(s, {"type": "command", "command": ["sh", "-c", "cat >> /dev/null"],
                             "events": ["needs_you", "done"], "agents": ["claude"], "includeScreen": 5})
        self.assertEqual(self.cli("sink", "add", "log", "--command", "true")[0], 1)  # exists
        self.assertEqual(self.cli("sink", "add", "x", "--command", "true", "--events", "bogus")[0], 1)
        self.assertEqual(self.cli("sink", "add", "y")[0], 1)  # neither kind
        self.assertEqual(self.cli("sink", "add", "z", "--command", "true", "--secret-env", "A")[0], 1)
        self.assertEqual(self.cli("sink", "test", "log")[0], 0)
        self.assertEqual(self.cli("sink", "add", "every", "--command", "true", "--events", "all")[0], 0)
        self.assertEqual(se.load_json(se.CONFIG_PATH, {})["sinks"]["every"]["events"], ["all"])
        self.assertIn("all", self.cli("sink", "ls")[1])
        self.assertEqual(self.cli("sink", "rm", "log")[0], 0)
        self.assertNotIn("log", se.load_json(se.CONFIG_PATH, {}).get("sinks", {}))

    # stuck

    def test_stuck_fires_once_until_the_status_changes(self):
        old = (se.dt.datetime.now(se.dt.timezone.utc) - se.dt.timedelta(minutes=30)).isoformat(timespec="seconds")
        tid = make_task("e00008", status="running", statusSince=old)["id"]
        self.sinks()
        se.check_stuck(tid)
        se.check_stuck(tid)
        self.assertEqual([e["event"] for e in task_events(tid)], ["task.stuck"])
        se.update_task(tid, status="ready")
        se.update_task(tid, status="running")
        se.check_stuck(tid)  # just changed: not stuck
        se.update_task(tid, statusSince=old)
        se.check_stuck(tid)
        self.assertEqual([e["event"] for e in task_events(tid)], ["task.stuck", "task.done", "task.stuck"])
        cfg = dict(self.saved, stuckMinutes=0)
        se.write_json(se.CONFIG_PATH, cfg)
        tid2 = make_task("e00009", status="running", statusSince=old)["id"]
        se.check_stuck(tid2)
        self.assertEqual(task_events(tid2), [])
        make_task("e0000a", status="ready", statusSince=old)
        se.write_json(se.CONFIG_PATH, self.saved)
        se.check_stuck("e0000a")
        self.assertEqual(task_events("e0000a"), [])

    # the log and `events`

    def test_events_since_and_json(self):
        tid = make_task("e0000b", status="running")["id"]
        se.update_task(tid, status="needs-you")
        se.update_task(tid, status="ready")
        first, second = task_events(tid)
        code, out, _ = self.cli("events", "--json", "--since", str(first["seq"]), "--task", tid)
        self.assertEqual([json.loads(x)["id"] for x in out.splitlines()], [second["id"]])
        code, out, _ = self.cli("events", "--json", "--since", first["id"], "--task", tid)
        self.assertEqual([json.loads(x)["id"] for x in out.splitlines()], [second["id"]])
        code, out, _ = self.cli("events", "--json", "--since", "2000-01-01T00:00:00Z", "--task", tid)
        self.assertEqual(len(out.splitlines()), 2)
        code, out, _ = self.cli("events", "--json", "--since", "2999-01-01T00:00:00+00:00")
        self.assertEqual(out, "")
        code, out, _ = self.cli("events", "-n", "1")
        self.assertIn("task.done", out)
        self.assertEqual(self.cli("events", "--since", "yesterday")[0], 1)

    def test_log_rotates_and_numbers_keep_counting(self):
        with mock.patch.object(se, "EVENTS_MAX_BYTES", 1):
            a = se.emit(make_task("e0000c"), "task.done")
            b = se.emit(make_task("e0000c"), "task.done")
        self.assertEqual(b["seq"], a["seq"] + 1)
        self.assertTrue(os.path.exists(se.EVENTS_PATH + ".1"))
        self.assertEqual([e["id"] for e in task_events("e0000c")][-1], b["id"])
        self.assertEqual(os.stat(se.EVENTS_PATH).st_mode & 0o777, 0o600)

    def test_emit_survives_a_broken_sinks_entry(self):
        cfg = dict(self.saved, sinks={"weird": {"default": True, "agents": 5}})
        se.write_json(se.CONFIG_PATH, cfg)
        ev = se.emit(make_task("e0000d"), "task.done")
        self.assertEqual(ev["event"], "task.done")


def webhook_server(statuses):
    """A local HTTP server answering with `statuses` in turn; returns it and
    the [(headers, body)] it received."""
    import http.server
    import threading as th
    got, left = [], list(statuses)

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            got.append(({k.lower(): v for k, v in self.headers.items()}, body))
            self.send_response(left.pop(0) if len(left) > 1 else left[0])
            self.end_headers()

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    th.Thread(target=server.serve_forever, daemon=True).start()
    return server, got


def verify_signature(test, headers, body):
    """Checked the way a Standard Webhooks receiver does, independently of speakeasy's code."""
    import base64
    import hashlib
    import hmac
    key = base64.b64decode(SECRET[len("whsec_"):])
    signed = f"{headers['webhook-id']}.{headers['webhook-timestamp']}.".encode() + body
    want = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    test.assertIn("v1," + want, headers["webhook-signature"].split(" "))
    test.assertLess(abs(time.time() - int(headers["webhook-timestamp"])), 300)


if __name__ == "__main__":
    unittest.main()
