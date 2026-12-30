"""Regression checks for the Orca 1.4.248 native wake contract."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("orchestra-auto", "orchestra-auto-zh")


class NativeWakeContract(unittest.TestCase):
    def test_retired_consumer_never_calls_orca_or_changes_state(self):
        for package in PACKAGES:
            with self.subTest(package=package), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                marker = root / "called"
                fake = root / "orca"
                fake.write_text("#!/bin/sh\ntouch '$MARKER'\n".replace("'$MARKER'", '"$MARKER"'))
                fake.chmod(0o755)
                state = root / "state"
                env = dict(os.environ, ORCA_CLI_COMMAND=str(fake), MARKER=str(marker))
                script = ROOT / "skills" / package / "scripts" / "inbox-loop.py"
                result = subprocess.run([sys.executable, str(script), "run:test", str(state), "run:test"],
                                        env=env, capture_output=True, text=True, timeout=10)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("native", result.stderr.lower())
                self.assertFalse(marker.exists())
                self.assertFalse(state.exists())

class ExecutableResolution(unittest.TestCase):
    def test_resolution_for_each_script_and_language(self):
        import importlib.util
        from unittest.mock import patch
        scenarios = [
            ({"ORCA_CLI_COMMAND": ""}, "linux", ""),
            ({"ORCA_CLI_COMMAND": "/tmp/custom", "ORCA_DEV_REPO_ROOT": "/dev"}, "linux", "/tmp/custom"),
            ({"ORCA_DEV_REPO_ROOT": "/dev"}, "linux", "orca-dev"),
            ({}, "linux", "orca-ide"),
            ({"ORCA_TERMINAL_HANDLE": "term"}, "linux", "orca"),
            ({"ORCA_AGENT_SESSION_ID": "session"}, "linux", "orca"),
            ({}, "darwin", "orca"),
        ]
        for package in PACKAGES:
            for script in ("preflight.py", "ledger.py", "visual-evidence.py"):
                path = ROOT / "skills" / package / "scripts" / script
                spec = importlib.util.spec_from_file_location("contract_test", path)
                assert spec is not None and spec.loader is not None
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                for environment, platform, expected in scenarios:
                    with self.subTest(package=package, script=script, environment=environment), \
                            patch.dict(os.environ, environment, clear=True), \
                            patch.object(sys, "platform", platform):
                        self.assertEqual(module.resolve_orca_cli(), expected)


class PreflightNativeWake(unittest.TestCase):
    def test_legacy_installation_cannot_claim_native_wake(self):
        import importlib.util
        for package in PACKAGES:
            path = ROOT / "skills" / package / "scripts" / "preflight.py"
            spec = importlib.util.spec_from_file_location("preflight_contract", path)
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            legacy = module._inbox_observation({"inbox": {"installed": True, "healthy": True}})
            self.assertEqual(legacy["outcome"], "unhealthy")
            actual = module._inbox_observation({"inbox": {"native_wake": True, "healthy": True}})
            self.assertEqual(actual["outcome"], "healthy")
            malformed = module._inbox_observation({"inbox": {"native_wake": True, "healthy": "yes"}})
            self.assertEqual(malformed["outcome"], "unhealthy")

class MessagingCapabilityTests(unittest.TestCase):
    def test_live_terminal_binding_uses_current_runtime_contract(self):
        """The TUI agent terminal shape proves identity from Orca's own inventory."""
        import importlib.util
        import json
        from unittest.mock import patch

        handle, pane = 'term_1', 'tab-1:leaf-2'

        class Runner:
            def __init__(self, leaf='leaf-2', contract=True, mailbox=True):
                self.leaf, self.contract, self.mailbox = leaf, contract, mailbox

            def run(self, argv, timeout=None):
                guide = (
                    'Orca wakes you. A wake\n  that names a `check` command (a terminal, or one\n'
                    '  message too large for a chat message) means run that command.'
                )
                outputs = {
                    ('--version',): '1.4.258\n',
                    ('skills', 'get', 'orchestration'): guide if self.contract else 'Orca wakes you.',
                    ('orchestration', 'check', '--help'): "default: return the bound Run's oldest unread FIFO batch and mark it handled. --retry-request If a check response was lost, rerun it with the --retry-request it printed to get the same batch. To find mail after losing context, run orca orchestration inbox --terminal <mailbox> --limit <n> --full",
                    ('orchestration', 'inbox', '--help'): '--terminal --full',
                    ('terminal', 'list', '--json'): json.dumps({'ok': True, 'result': {'terminals': [
                        {'handle': handle, 'tabId': 'tab-1', 'leafId': self.leaf,
                         'connected': True, 'orphaned': False}]}}),
                    ('orchestration', 'inbox', '--terminal', handle, '--limit', '1', '--json'):
                        json.dumps({'ok': self.mailbox, 'result': {'messages': []}}),
                }
                return {'returncode': 0, 'stdout': outputs.get(tuple(argv[1:]), ''), 'stderr': ''}

        context = {'messaging': {'legacy_migration_complete': True,
                                 'migration_evidence_ref': 'inventory'}}
        environment = {'ORCA_TERMINAL_HANDLE': handle, 'ORCA_AGENT_PANE': pane,
                       'ORCA_STRUCTURED_SESSION': '', 'ORCA_AGENT_SESSION_ID': ''}
        for package in PACKAGES:
            spec = importlib.util.spec_from_file_location(
                'terminal_binding_preflight', ROOT / 'skills' / package / 'scripts' / 'preflight.py')
            assert spec is not None and spec.loader is not None
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            with self.subTest(package=package), patch.dict(os.environ, environment):
                item = module._check_messaging(context, Runner())
                self.assertEqual(item['result'], 'pass')
                self.assertEqual(item['observed']['session_source'], 'live_terminal_binding')
                self.assertTrue(item['observed']['terminal_probe']['contract'])
                self.assertEqual(module._check_messaging(context, Runner(leaf='leaf-9'))['result'], 'fail')
                self.assertEqual(module._check_messaging(context, Runner(contract=False))['result'], 'fail')
                self.assertEqual(module._check_messaging(context, Runner(mailbox=False))['result'], 'fail')
                self.assertEqual(module._check_messaging({}, Runner())['result'], 'fail')

    def test_live_structured_chat_uses_current_runtime_contract(self):
        import importlib.util
        import json
        from unittest.mock import patch

        class Runner:
            def __init__(self, live=True, session='session-1', chat_contract=True):
                self.live, self.session, self.chat_contract = live, session, chat_contract

            def run(self, argv, timeout=None):
                outputs = {
                    ('--version',): '1.4.250',
                    ('status', '--json'): json.dumps({'ok': True, 'result': {'caller': {
                        'orcaSessionId': self.session, 'live': self.live}}}),
                    ('skills', 'get', 'orchestration'): ('Orca wakes you. In a chat, each message arrives whole as its own message' if self.chat_contract else 'Orca wakes you.'),
                    ('orchestration', 'check', '--help'): "default: return the bound Run's oldest unread FIFO batch and mark it handled. --retry-request If a check response was lost, rerun it with the --retry-request it printed to get the same batch. To find mail after losing context, run orca orchestration inbox --terminal <mailbox> --limit <n> --full",
                    ('orchestration', 'inbox', '--help'): '--terminal --full',
                }
                return {'returncode': 0, 'stdout': outputs.get(tuple(argv[1:]), ''), 'stderr': ''}

        context = {'messaging': {'legacy_migration_complete': True, 'migration_evidence_ref': 'inventory'}}
        for package in PACKAGES:
            spec = importlib.util.spec_from_file_location('live_chat_preflight', ROOT / 'skills' / package / 'scripts' / 'preflight.py')
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            with self.subTest(package=package), patch.dict(os.environ, {'ORCA_STRUCTURED_SESSION': '1', 'ORCA_AGENT_SESSION_ID': 'session-1'}, clear=True):
                self.assertEqual(module._check_messaging(context, Runner())['result'], 'pass')
                self.assertEqual(module._check_messaging(context, Runner(live=False))['result'], 'fail')
                self.assertEqual(module._check_messaging(context, Runner(session=''))['result'], 'fail')
                self.assertEqual(module._check_messaging(context, Runner(chat_contract=False))['result'], 'fail')
                self.assertEqual(module._check_messaging({}, Runner())['result'], 'fail')
                with patch.dict(os.environ, {'ORCA_STRUCTURED_SESSION': '0'}):
                    self.assertEqual(module._check_messaging(context, Runner())['result'], 'fail')

    def test_bot_structured_session_in_folder_workspace_passes_messaging_probe(self):
        import importlib.util
        import json
        from unittest.mock import patch

        class Runner:
            def __init__(self):
                self.calls = []

            def run(self, argv, timeout=None):
                self.calls.append(list(argv))
                outputs = {
                    ('--version',): '1.4.265',
                    ('status', '--json'): json.dumps({'ok': True, 'result': {'caller': {
                        'orcaSessionId': 'bot-session-1', 'live': True}}}),
                    ('skills', 'get', 'orchestration'): (
                        'Orca wakes you. In a chat, each message arrives whole as its own message'
                    ),
                    ('orchestration', 'check', '--help'): (
                        "default: return the bound Run's oldest unread FIFO batch and mark it handled. "
                        "--retry-request If a check response was lost, rerun it with the --retry-request "
                        "it printed to get the same batch. To find mail after losing context, run orca "
                        "orchestration inbox --terminal <mailbox> --limit <n> --full"
                    ),
                    ('orchestration', 'inbox', '--help'): '--terminal --full',
                }
                return {'returncode': 0, 'stdout': outputs.get(tuple(argv[1:]), ''), 'stderr': ''}

        context = {'messaging': {'legacy_migration_complete': True, 'migration_evidence_ref': 'bot-native'}}
        bot_env = {
            'ORCA_STRUCTURED_SESSION': '1',
            'ORCA_AGENT_SESSION_ID': 'bot-session-1',
            'ORCA_WORKSPACE_ID': 'folder:orchestra-auto-bot',
            'ORCA_WORKSPACE_ROOT': '/tmp/orca-bots/orchestra-auto',
            'ORCA_TERMINAL_HANDLE': '',
            'ORCA_AGENT_PANE': '',
        }
        for package in PACKAGES:
            spec = importlib.util.spec_from_file_location(
                'bot_chat_preflight', ROOT / 'skills' / package / 'scripts' / 'preflight.py')
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            runner = Runner()
            with self.subTest(package=package), patch.dict(os.environ, bot_env, clear=True):
                item = module._check_messaging(context, runner)
                self.assertEqual(item['result'], 'pass')
                self.assertEqual(item['observed']['session_source'], 'live_structured_chat')
                self.assertEqual(item['observed']['terminal_probe'], {})
                self.assertNotIn(['orca', 'terminal', 'list', '--json'], runner.calls)

    def test_future_version_with_matching_contract_passes_with_session_evidence(self):
        import importlib.util
        class Runner:
            def run(self, argv, timeout=None):
                outputs = {
                    ('--version',): '9.99.999\n',
                    ('skills', 'get', 'orchestration'): 'Orca wakes you.',
                    ('orchestration', 'check', '--help'): "default: return the bound Run's oldest unread FIFO batch and mark it handled. --retry-request If a check response was lost, rerun it with the --retry-request it printed to get the same batch. To find mail after losing context, run orca orchestration inbox --terminal <mailbox> --limit <n> --full",
                    ('orchestration', 'inbox', '--help'): '--terminal --full',
                }
                return {'returncode': 0, 'stdout': outputs[tuple(argv[1:])], 'stderr': ''}
        context = {'messaging': {'native_wake_confirmed': True, 'source': 'live_preamble',
                   'evidence_ref': 'fixture', 'legacy_migration_complete': True,
                   'migration_evidence_ref': 'fixture'}}
        for package in PACKAGES:
            spec = importlib.util.spec_from_file_location('preflight_14250', ROOT / 'skills' / package / 'scripts' / 'preflight.py')
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            with self.subTest(package=package):
                self.assertEqual(module._check_messaging(context, Runner())['result'], 'pass')
                self.assertEqual(module._check_messaging({}, Runner())['result'], 'fail')
                class MissingRecovery(Runner):
                    def run(self, argv, timeout=None):
                        result = super().run(argv, timeout)
                        if argv[1:] == ['orchestration', 'check', '--help']:
                            result['stdout'] = result['stdout'].replace('get the same batch', 'discard the batch')
                        return result
                self.assertEqual(module._check_messaging(context, MissingRecovery())['result'], 'fail')

    def test_dispatch_is_blocked_when_wake_or_recovery_is_unverified(self):
        import importlib.util
        for package in PACKAGES:
            path = ROOT / 'skills' / package / 'scripts' / 'preflight.py'
            spec = importlib.util.spec_from_file_location('preflight_message_test', path)
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            class Runner:
                def __init__(self, missing=None):
                    self.missing = missing
                def run(self, argv, timeout=None):
                    key = tuple(argv[1:])
                    outputs = {
                        ('--version',): '1.4.248\n',
                        ('skills', 'get', 'orchestration'): 'Orca wakes you.\nWhen Orca wakes you',
                        ('orchestration', 'check', '--help'): "default: return the bound Run's oldest unread FIFO batch and mark it handled. --retry-request If a check response was lost, rerun it with the --retry-request it printed to get the same batch. To find mail after losing context, run orca orchestration inbox --terminal <mailbox> --limit <n> --full",
                        ('orchestration', 'inbox', '--help'): '--terminal --full',
                    }
                    return {'returncode': 1 if key == self.missing else 0,
                            'stdout': outputs.get(key, ''), 'stderr': ''}
            good = {'messaging': {'native_wake_confirmed': True,
                                  'source': 'live_preamble', 'evidence_ref': 'session evidence',
                                  'legacy_migration_complete': True,
                                  'migration_evidence_ref': 'inventory evidence'}}
            with self.subTest(package=package):
                self.assertEqual(module._check_messaging(good, Runner())['result'], 'pass')
                self.assertEqual(module._check_messaging({}, Runner())['result'], 'fail')
                incomplete = {'messaging': dict(good['messaging'], legacy_migration_complete=False)}
                self.assertEqual(module._check_messaging(incomplete, Runner())['result'], 'fail')
                self.assertEqual(module._check_messaging(good, Runner(('orchestration', 'inbox', '--help')))['result'], 'fail')
                class NegativeRunner(Runner):
                    def run(self, argv, timeout=None):
                        result = super().run(argv, timeout)
                        if argv[1:] == ['orchestration', 'check', '--help']:
                            result['stdout'] = 'does not mark it handled --retry-request'
                        return result
                self.assertEqual(module._check_messaging(good, NegativeRunner())['result'], 'fail')
                class RewordedRunner(Runner):
                    def run(self, argv, timeout=None):
                        result = super().run(argv, timeout)
                        if argv[1:] == ['orchestration', 'check', '--help']:
                            result['stdout'] = 'returns the oldest unread FIFO batch and immediately marks it handled --retry-request'
                        return result
                self.assertEqual(module._check_messaging(good, RewordedRunner())['result'], 'fail')
                class HarmlessParaphraseRunner(Runner):
                    def run(self, argv, timeout=None):
                        result = super().run(argv, timeout)
                        if argv[1:] == ['skills', 'get', 'orchestration']:
                            result['stdout'] = 'Orca wakes you reliably on delivery.'
                        elif argv[1:] == ['orchestration', 'check', '--help']:
                            result['stdout'] = (
                                'Returns the oldest unread FIFO batch and marks it handled; '
                                'pass --retry-request to recover the same batch or run '
                                'orca orchestration inbox --terminal <id> --full.'
                            )
                        return result
                self.assertEqual(module._check_messaging(good, HarmlessParaphraseRunner())['result'], 'pass')
                item = module._check_messaging({}, Runner())
                overrides = module._apply_overrides([item], [{'item': 'message-capability', 'by': 'human', 'reason': 'skip'}])
                self.assertFalse(overrides[0]['applied'])
                self.assertTrue(module._blocking_decision([item], overrides)['blocked'])

class MessagingNegationScopeTests(unittest.TestCase):
    """A negation fails the gate only when it lands on the handled contract.

    Orca documents every check mode on one help page, so a bare phrase scan reads an
    unrelated sentence as a contract change: ``--peek`` says it returns unread messages
    "without marking them read", and that is about a read cursor, not about the consuming
    check marking its FIFO batch handled. The gate must ignore it and still fail closed
    when the selected CLI really drops the handled semantics.
    """

    REAL_CHECK_HELP = (
        "Usage: orca orchestration check [--terminal <handle>] [--run <run_id>] "
        "[--ack <delivery_id>] [--unread | --peek | --all] [--retry-request <id>] [--json]\n"
        "  default: return the bound Run's oldest unread FIFO batch and mark it handled.\n"
        "  --ack: optional; acknowledges a batch from an older Orca that does not mark it.\n"
        "  --peek: return only unread messages without marking them read.\n"
        "  --all: return recent messages for the handle; does not mark read.\n"
        "Notes:\n"
        "  A consuming check marks the batch it returns as handled, so the next check "
        "returns newer mail; no --ack is needed.\n"
        "  A script that only watches the inbox must use --peek (including --peek --wait) "
        "and must never --ack, or it takes mail the agent never sees.\n"
        "  If a check response was lost, rerun it with the --retry-request it printed to "
        "get the same batch. To find mail after losing context, run orca orchestration "
        "inbox --terminal <mailbox> --limit <n> --full\n"
    )

    @staticmethod
    def _module(package):
        import importlib.util
        path = ROOT / "skills" / package / "scripts" / "preflight.py"
        spec = importlib.util.spec_from_file_location("negation_scope_preflight", path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_unrelated_negations_do_not_fail_the_contract(self):
        for package in PACKAGES:
            module = self._module(package)
            # The gate probes exactly what _check_messaging probes: whitespace collapsed
            # and lower-cased, because the help page wraps and changes case freely.
            check = module._collapse(self.REAL_CHECK_HELP).lower()
            with self.subTest(package=package):
                self.assertEqual(module._handled_negation(check), "")
                self.assertTrue(module._messaging_contract_known("orca wakes you.", check))

    def test_negations_aimed_at_handled_still_fail_closed(self):
        negations = (
            "default: return the oldest unread FIFO batch; it does not mark it handled.",
            "default: return the oldest unread FIFO batch. It never marks it handled.",
            "default: return the FIFO batch without marking it handled.",
            "default: return the FIFO batch without marking the batch as handled.",
            "checks no longer mark the batch as handled; --retry-request replays the same batch.",
            "a check leaves its FIFO batch unhandled; --retry-request replays the same batch.",
            "a lost response discards the batch; --retry-request replays the same batch.",
        )
        for package in PACKAGES:
            module = self._module(package)
            for text in negations:
                with self.subTest(package=package, text=text):
                    self.assertTrue(module._handled_negation(text.lower()), text)
                    self.assertFalse(
                        module._messaging_contract_known("Orca wakes you.", text.lower()), text)

    def test_message_capability_passes_on_the_current_help_page(self):
        for package in PACKAGES:
            module = self._module(package)
            self_help = self.REAL_CHECK_HELP

            class Runner:
                def run(self, argv, timeout=None):
                    outputs = {
                        ("--version",): "1.4.248\n",
                        ("skills", "get", "orchestration"): "Orca wakes you.\n",
                        ("orchestration", "check", "--help"): self_help,
                        ("orchestration", "inbox", "--help"): "--terminal --full",
                    }
                    key = tuple(argv[1:])
                    return {"returncode": 0 if key in outputs else 1,
                            "stdout": outputs.get(key, ""), "stderr": ""}

            context = {"messaging": {
                "native_wake_confirmed": True, "source": "live_preamble",
                "evidence_ref": "session evidence", "legacy_migration_complete": True,
                "migration_evidence_ref": "inventory evidence"}}
            with self.subTest(package=package):
                item = module._check_messaging(context, Runner())
                self.assertEqual(item["result"], "pass", item["note"])
                self.assertEqual(item["observed"]["semantic_basis"], "documented_contract")
                self.assertEqual(item["observed"]["handled_negation"], "")
                self.assertEqual(item["evidence_ref"], "session evidence")

class MessagingVersionAdaptationTests(unittest.TestCase):
    def test_first_session_and_evidence_bound_human_review(self):
        import hashlib
        import importlib.util
        outputs = {
            ('--version',): '2.0.0\n',
            ('skills', 'get', 'orchestration'): 'Messages wake the coordinator in this session.',
            ('orchestration', 'check', '--help'): 'A read handles the batch. --retry-request',
            ('orchestration', 'inbox', '--help'): '--terminal --full',
        }
        class Runner:
            def __init__(self, data): self.data = data
            def run(self, argv, timeout=None):
                value = self.data.get(tuple(argv[1:]))
                return {'returncode': 0 if value is not None else 1,
                        'stdout': value or '', 'stderr': ''}
        hashes = {'/'.join(key): hashlib.sha256(value.encode()).hexdigest()
                  for key, value in outputs.items()}
        messaging = {'native_wake_confirmed': True, 'source': 'live_preamble',
                     'evidence_ref': 'live preamble promises wake for this session',
                     'legacy_migration_complete': True, 'migration_evidence_ref': 'first session inventory',
                     'human_verification': {'reviewed_by': 'human', 'evidence_ref': 'review evidence',
                                            'version': '2.0.0', 'probe_sha256': hashes,
                                            'native_wake': True, 'handled_check': True,
                                            'retry_recovery': True, 'inbox_recovery': True}}
        for package in PACKAGES:
            spec = importlib.util.spec_from_file_location('version_probe', ROOT / 'skills' / package / 'scripts/preflight.py')
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            with self.subTest(package=package):
                self.assertEqual(module._check_messaging({'messaging': messaging}, Runner(outputs))['result'], 'pass')
                incomplete_review = dict(messaging)
                incomplete_review['human_verification'] = dict(messaging['human_verification'], handled_check=False)
                self.assertEqual(module._check_messaging({'messaging': incomplete_review}, Runner(outputs))['result'], 'fail')
                wrong_version = dict(messaging)
                wrong_version['human_verification'] = dict(messaging['human_verification'], version='1.0.0')
                self.assertEqual(module._check_messaging({'messaging': wrong_version}, Runner(outputs))['result'], 'fail')
                no_review = dict(messaging); no_review.pop('human_verification')
                self.assertEqual(module._check_messaging({'messaging': no_review}, Runner(outputs))['result'], 'fail')
                changed = dict(outputs); changed[('orchestration', 'check', '--help')] = 'unsupported --retry-request'
                self.assertEqual(module._check_messaging({'messaging': messaging}, Runner(changed))['result'], 'fail')
                unsupported = dict(outputs); unsupported.pop(('orchestration', 'inbox', '--help'))
                self.assertEqual(module._check_messaging({'messaging': messaging}, Runner(unsupported))['result'], 'fail')

    def test_live_1_4_265_guide_and_help_wording_pass_without_human_override(self):
        """Captured Orca 1.4.265 guide/help phrasing must satisfy _check_messaging directly."""
        import importlib.util
        import json
        from unittest.mock import patch

        guide_1_4_265 = (
            "## When Orca wakes you\n"
            "- In a chat, each message arrives whole as its own message: act on it. A wake\n"
            "  that names a `check` command (a terminal, or one message too large for a chat\n"
            "  message) means run that command.\n"
        )
        check_help_1_4_265 = (
            "Usage: orca orchestration check [--terminal <handle>] [--run <run_id>] "
            "[--ack <delivery_id>] [--unread | --peek | --all] [--types <type,...>] "
            "[--format] [--wait] [--timeout-ms <n>] [--retry-request <id>] [--json]\n"
            "  default: return the bound Run's oldest unread FIFO batch and mark it handled.\n"
            "  --peek: return only unread messages without marking them read.\n"
            "  --retry-request <id>  Reissue an earlier request by its ID; replays its result instead of repeating it\n"
            "Notes:\n"
            "  A consuming check marks the batch it returns as handled, so the next check returns newer mail; no --ack is needed.\n"
            "  If a check response was lost, rerun it with the --retry-request it printed to get the same batch. "
            "To find mail after losing context, run orca orchestration inbox --terminal <mailbox> --limit <n> --full\n"
        )
        inbox_help_1_4_265 = (
            "Usage: orca orchestration inbox [--limit <n>] [--terminal <handle>] [--run <run_id>] [--full] [--json]\n"
            "  --terminal <handle>  Runtime-issued terminal handle\n"
            "  --full                 Print the full record Orca returned instead of the concise view\n"
        )
        handle, pane = "term_1", "tab-1:leaf-2"

        class Runner:
            def run(self, argv, timeout=None):
                outputs = {
                    ("--version",): "1.4.265\n",
                    ("skills", "get", "orchestration"): guide_1_4_265,
                    ("orchestration", "check", "--help"): check_help_1_4_265,
                    ("orchestration", "inbox", "--help"): inbox_help_1_4_265,
                    ("terminal", "list", "--json"): json.dumps({
                        "ok": True,
                        "result": {"terminals": [{
                            "handle": handle, "tabId": "tab-1", "leafId": "leaf-2",
                            "connected": True, "orphaned": False,
                        }]},
                    }),
                    ("orchestration", "inbox", "--terminal", handle, "--limit", "1", "--json"):
                        json.dumps({"ok": True, "result": {"messages": []}}),
                }
                value = outputs.get(tuple(argv[1:]))
                return {"returncode": 0 if value is not None else 1,
                        "stdout": value or "", "stderr": ""}

        migration = {"legacy_migration_complete": True, "migration_evidence_ref": "native"}
        for package in PACKAGES:
            spec = importlib.util.spec_from_file_location(
                "contract_1_4_265", ROOT / "skills" / package / "scripts" / "preflight.py"
            )
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            with self.subTest(package=package), patch.dict(
                os.environ, {"ORCA_TERMINAL_HANDLE": handle, "ORCA_AGENT_PANE": pane}, clear=True
            ):
                item = module._check_messaging({"messaging": migration}, Runner())
                self.assertEqual(item["result"], "pass", item["note"])
                self.assertEqual(item["observed"]["semantic_basis"], "documented_contract")
                self.assertEqual(item["observed"]["session_source"], "live_terminal_binding")

    def test_live_1_4_277_guide_and_help_wording_pass_without_human_override(self):
        """Captured Orca 1.4.277 guide/help phrasing must satisfy _check_messaging directly."""
        import importlib.util
        import json
        from unittest.mock import patch

        guide_1_4_277 = (
            "## When Orca wakes you\n"
            "- In a chat, each message arrives whole as its own message: act on it. A wake\n"
            "  that names a `check` command (a terminal, or one message too large for a chat\n"
            "  message) means run that command.\n"
            "- Lost track? `ORCA orchestration inbox --terminal run:<run_id> --limit 50`\n"
            "  shows mail `check` already handled.\n"
        )
        check_help_1_4_277 = (
            "Usage: orca orchestration check [--terminal <handle>] [--run <run_id>] "
            "[--ack <delivery_id>] [--unread | --peek | --all] [--types <type,...>] "
            "[--format] [--wait] [--timeout-ms <n>] [--retry-request <id>] [--json]\n"
            "  default: return the bound Run's oldest unread FIFO batch and mark it handled.\n"
            "  --peek: return only unread messages without marking them read.\n"
            "  --retry-request <id>  Reissue an earlier request by its ID; replays its result instead of repeating it\n"
            "Notes:\n"
            "  A consuming check marks the batch it returns as handled, so the next check returns newer mail; no --ack is needed.\n"
            "  If a check response was lost, rerun it with the --retry-request it printed to get the same batch. "
            "To find mail after losing context, run orca orchestration inbox --terminal <mailbox> --limit <n> --full and name the mailbox: "
            "run:<run_id> for a coordinator's bound Run, or dispatch:<dispatch_id> for a worker, including mail it read before it bound a helper Run.\n"
        )
        inbox_help_1_4_277 = (
            "Usage: orca orchestration inbox [--limit <n>] [--terminal <handle>] [--run <run_id>] [--full] [--json]\n"
            "Options:\n"
            "  --pairing-code <code>  Run against a remote Orca server using an orca://pair?... code\n"
            "  --environment <selector> Run against a saved paired Orca server (id or name), or `local` for this machine's own Orca over ORCA_ENVIRONMENT/ORCA_PAIRING_CODE; terminal handles belong to the server that issued them\n"
            "  --terminal <handle>  Runtime-issued terminal handle\n"
            "  --full                 Print the full record Orca returned instead of the concise view\n"
        )

        class Runner:
            def __init__(self):
                self.calls = []

            def run(self, argv, timeout=None):
                self.calls.append(list(argv))
                outputs = {
                    ("--version",): "1.4.277\n",
                    ("skills", "get", "orchestration", "--environment", "local"): guide_1_4_277,
                    ("orchestration", "check", "--help"): check_help_1_4_277,
                    ("orchestration", "inbox", "--help"): inbox_help_1_4_277,
                    ("status", "--json", "--environment", "local"): json.dumps({
                        "ok": True,
                        "result": {"caller": {"orcaSessionId": "session-14277", "live": True}},
                    }),
                }
                value = outputs.get(tuple(argv[1:]))
                return {"returncode": 0 if value is not None else 1,
                        "stdout": value or "", "stderr": ""}

        migration = {"legacy_migration_complete": True, "migration_evidence_ref": "native"}
        for package in PACKAGES:
            spec = importlib.util.spec_from_file_location(
                "contract_1_4_277", ROOT / "skills" / package / "scripts" / "preflight.py"
            )
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            runner = Runner()
            env = {
                "ORCA_STRUCTURED_SESSION": "1",
                "ORCA_AGENT_SESSION_ID": "session-14277",
                "ORCA_ENVIRONMENT": "paired-remote",
            }
            with self.subTest(package=package), patch.dict(os.environ, env, clear=True):
                item = module._check_messaging({"messaging": migration}, runner)
                self.assertEqual(item["result"], "pass", item["note"])
                self.assertEqual(item["observed"]["semantic_basis"], "documented_contract")
                self.assertEqual(item["observed"]["session_source"], "live_structured_chat")
                self.assertIn(["orca", "--version"], runner.calls)
                self.assertIn(["orca", "status", "--json", "--environment", "local"], runner.calls)
                self.assertIn(["orca", "orchestration", "check", "--help"], runner.calls)
                self.assertIn(["orca", "orchestration", "inbox", "--help"], runner.calls)

    def test_live_1_4_304_guide_and_help_wording_pass_without_human_override(self):
        """Captured Orca 1.4.304 guide/help phrasing must satisfy _check_messaging directly."""
        import importlib.util
        import json
        from unittest.mock import patch

        guide_1_4_304 = (
            "## When Orca wakes you\n"
            "- In a chat, each message arrives whole as its own message: act on it. A wake\n"
            "  that names a `check` command (a terminal, or one message too large for a chat\n"
            "  message) means run that command.\n"
            "- Lost track? `ORCA orchestration inbox --terminal run:<run_id> --limit 50`\n"
            "  shows mail `check` already handled.\n"
            "Finished workers close on their own unless `worker-list` gives one a `next`; follow\n"
            "it. Kept-open workers, including new-workspace ones, stay open for the user.\n"
            "A closing worker also closes the setup terminal and startup tabs its start opened,\n"
            "and terminals it created without `--keep-open` (workers started before this version,\n"
            "or on a legacy paired host, have none); a failed setup stays open.\n"
        )
        check_help_1_4_304 = (
            "Usage: orca orchestration check [--terminal <handle>] [--run <run_id>] "
            "[--ack <delivery_id>] [--unread | --peek | --all] [--types <type,...>] "
            "[--format] [--wait] [--timeout-ms <n>] [--retry-request <id>] [--json]\n"
            "  default: return the bound Run's oldest unread FIFO batch and mark it handled.\n"
            "  --peek: return only unread messages without marking them read.\n"
            "  --retry-request <id>  Reissue an earlier request by its ID; replays its result instead of repeating it\n"
            "Notes:\n"
            "  A consuming check marks the batch it returns as handled, so the next check returns newer mail; no --ack is needed.\n"
            "  If a check response was lost, rerun it with the --retry-request it printed to get the same batch. "
            "To find mail after losing context, run orca orchestration inbox --terminal <mailbox> --limit <n> --full and name the mailbox: "
            "run:<run_id> for a coordinator's bound Run, or dispatch:<dispatch_id> for a worker, including mail it read before it bound a helper Run.\n"
        )
        inbox_help_1_4_304 = (
            "Usage: orca orchestration inbox [--limit <n>] [--terminal <handle>] [--run <run_id>] [--full] [--json]\n"
            "Options:\n"
            "  --pairing-code <code>  Run against a remote Orca server using an orca://pair?... code\n"
            "  --environment <selector> Run against a saved paired Orca server (id or name), or `local` for this machine's own Orca over ORCA_ENVIRONMENT/ORCA_PAIRING_CODE; terminal handles belong to the server that issued them\n"
            "  --terminal <handle>  Runtime-issued terminal handle\n"
            "  --full                 Print the full record Orca returned instead of the concise view\n"
            "Notes:\n"
            "  Without --terminal or --run it lists every mailbox on this Orca. --run <run_id> keeps all mail in that Run, including mail to its workers; --terminal run:<run_id> keeps only the coordinator mailbox.\n"
        )

        class Runner:
            def __init__(self):
                self.calls = []

            def run(self, argv, timeout=None):
                self.calls.append(list(argv))
                outputs = {
                    ("--version",): "1.4.304\n",
                    ("skills", "get", "orchestration", "--environment", "local"): guide_1_4_304,
                    ("orchestration", "check", "--help"): check_help_1_4_304,
                    ("orchestration", "inbox", "--help"): inbox_help_1_4_304,
                    ("status", "--json", "--environment", "local"): json.dumps({
                        "ok": True,
                        "result": {"caller": {"orcaSessionId": "session-14304", "live": True}},
                    }),
                }
                value = outputs.get(tuple(argv[1:]))
                return {"returncode": 0 if value is not None else 1,
                        "stdout": value or "", "stderr": ""}

        migration = {"legacy_migration_complete": True, "migration_evidence_ref": "native"}
        for package in PACKAGES:
            spec = importlib.util.spec_from_file_location(
                "contract_1_4_304", ROOT / "skills" / package / "scripts" / "preflight.py"
            )
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            runner = Runner()
            env = {
                "ORCA_STRUCTURED_SESSION": "1",
                "ORCA_AGENT_SESSION_ID": "session-14304",
                "ORCA_ENVIRONMENT": "paired-remote",
            }
            with self.subTest(package=package), patch.dict(os.environ, env, clear=True):
                item = module._check_messaging({"messaging": migration}, runner)
                self.assertEqual(item["result"], "pass", item["note"])
                self.assertEqual(item["observed"]["semantic_basis"], "documented_contract")
                self.assertEqual(item["observed"]["session_source"], "live_structured_chat")
                self.assertIn(["orca", "--version"], runner.calls)
                self.assertIn(["orca", "status", "--json", "--environment", "local"], runner.calls)
                self.assertIn(["orca", "orchestration", "check", "--help"], runner.calls)
                self.assertIn(["orca", "orchestration", "inbox", "--help"], runner.calls)

    def test_live_1_4_316_guide_and_help_wording_pass_without_human_override(self):
        """Captured Orca 1.4.316 guide/help phrasing must satisfy _check_messaging directly."""
        import importlib.util
        import json
        from unittest.mock import patch

        guide_1_4_316 = (
            "- If `worker-start` fails with a `failedStage`, do not rerun it; load\n"
            "  `references/recovery-and-cleanup.md`. Without a `failedStage` (such as\n"
            "  `runtime_unavailable`), do only what the CLI prints, including a rerun it\n"
            "  asks for.\n"
            "\n"
            "## When Orca wakes you\n"
            "\n"
            "- In a chat, each message arrives whole as its own message: act on it. A wake\n"
            "  that names a `check` command (a terminal, or one message too large for a chat\n"
            "  message) means run that command. Answer a `question` with\n"
            "  `ORCA orchestration reply --id <message_id> --body '<answer>'` when the answer\n"
            "  follows from the task or the user's instructions; otherwise ask the user first.\n"
            "  While you ask the user, keep the worker (the question's `from`) waiting with\n"
            "  `ORCA orchestration send --to dispatch:<dispatch_id> --thread-id <message_id> --subject 'Asking the user' --body '<what you asked>'`.\n"
            "- An `escalation` with `stopReason` means the worker stopped without\n"
            "  `worker_done`: for `lost`, inspect `worker-show` first — the original agent\n"
            "  may still be running, and `unverifiable` liveness does not authorize sending\n"
            "  mail or retrying (report the uncertainty instead); for `exited`, process exit\n"
            "  is confirmed — stop if needed, then retry it or tell the user; for other stop\n"
            "  reasons, steer it with `send`, stop and retry it, or tell the user.\n"
            "- A `worker_done` settles its Task; never mark a reported failure completed.\n"
            "- When every worker has settled, report to the user per Task: outcome,\n"
            "  evidence, open blockers.\n"
            "- Lost track? `ORCA orchestration inbox --terminal run:<run_id> --limit 50`\n"
            "  shows mail `check` already handled.\n"
            "\n"
            "Finished workers close on their own unless `worker-list` gives one a `next`; follow\n"
            "it. Kept-open workers, including new-workspace ones, stay open for the user.\n"
            "A closing worker also closes the setup terminal and startup tabs its start opened,\n"
            "and terminals it created without `--keep-open` (workers started before this version,\n"
            "or on a legacy paired host, have none); a failed setup stays open.\n"
            "`send` reopens a closed worker when you need it again.\n"
            "Start a worker in your workspace with `--keep-open` when the user will keep using\n"
            "its chat after it reports: they want to watch it or talk to it. To keep one already\n"
            "started, run\n"
            "`ORCA orchestration worker-keep-open --dispatch <dispatch_id>`.\n"
        )
        check_help_1_4_316 = (
            "orca orchestration check\n"
            "\n"
            "Usage: orca orchestration check [--terminal <handle>] [--run <run_id>] "
            "[--ack <delivery_id>] [--unread | --peek | --all] [--types <type,...>] "
            "[--format] [--wait] [--timeout-ms <n>] [--retry-request <id>] [--json]\n"
            "  default: return the bound Run's oldest unread FIFO batch and mark it handled.\n"
            "  --ack: optional; acknowledges a batch from an older Orca that does not mark it.\n"
            "  --peek: return only unread messages without marking them read.\n"
            "  --all: return recent messages for the handle; does not mark read.\n"
            "  --wait: block until a matching message arrives or --timeout-ms expires.\n"
            "          Emits JSON keepalive lines to stderr every 15s so the caller can\n"
            "          tell the process is alive. `_keepalive` is unrelated to heartbeat\n"
            "          messages; `_heartbeat` remains as a deprecated compatibility alias.\n"
            "          Filter with `jq \"select(._keepalive|not)\"` when merging streams.\n"
            "\n"
            "Check this agent's messages\n"
            "\n"
            "Options:\n"
            "  --help                 Show this help message\n"
            "  --json                 Emit machine-readable JSON\n"
            "  --pairing-code <code>  Run against a remote Orca server using an orca://pair?... code\n"
            "  --environment <selector> Run against a saved paired Orca server (id or name), a WSL host it relays (the `relayed-wsl:` selector `orca host list --include-wsl` prints), or `local` for this machine's own Orca over ORCA_ENVIRONMENT/ORCA_PAIRING_CODE; terminal handles belong to the server that issued them\n"
            "  --terminal <handle>  Runtime-issued terminal handle\n"
            "  --run\n"
            "  --ack\n"
            "  --unread\n"
            "  --peek\n"
            "  --all\n"
            "  --types\n"
            "  --format               Also render the returned rows as local text\n"
            "  --wait\n"
            "  --timeout-ms <ms>     Maximum wait time before timing out\n"
            "  --retry-request <id>  Reissue an earlier request by its ID; replays its result instead of repeating it\n"
            "  --full                 Print the full record Orca returned instead of the concise view\n"
            "\n"
            "Notes:\n"
            "  On Windows PowerShell, quote comma-separated type filters, e.g. --types \"worker_done,escalation\".\n"
            "  --types is the wake condition for --wait; a returned Delivery is always the whole FIFO batch, so it is never filtered by type. Without --wait it has no effect on consuming checks. Only --peek and --all filter their rows.\n"
            "  --format renders the returned rows as local text only; it never writes to another terminal.\n"
            "  A consuming check marks the batch it returns as handled, so the next check returns newer mail; no --ack is needed. Several --wait calls may wait on one inbox; waiting reserves nothing, listeners woken by the same arrival get the same Delivery, and --ack of a handled Delivery is a no-op. Consuming checks belong to the agent itself. A script that only watches the inbox must use --peek (including --peek --wait) and must never --ack, or it takes mail the agent never sees. If a check response was lost, rerun it with the --retry-request it printed to get the same batch. To find mail after losing context, run orca orchestration inbox --terminal <mailbox> --limit <n> --full and name the mailbox: run:<run_id> for a coordinator's bound Run, or dispatch:<dispatch_id> for a worker, including mail it read before it bound a helper Run.\n"
        )
        inbox_help_1_4_316 = (
            "orca orchestration inbox\n"
            "\n"
            "Usage: orca orchestration inbox [--limit <n>] [--terminal <handle>] [--run <run_id>] [--full] [--json]\n"
            "\n"
            "Show messages across (or for) recipients\n"
            "\n"
            "Options:\n"
            "  --help                 Show this help message\n"
            "  --json                 Emit machine-readable JSON\n"
            "  --pairing-code <code>  Run against a remote Orca server using an orca://pair?... code\n"
            "  --environment <selector> Run against a saved paired Orca server (id or name), a WSL host it relays (the `relayed-wsl:` selector `orca host list --include-wsl` prints), or `local` for this machine's own Orca over ORCA_ENVIRONMENT/ORCA_PAIRING_CODE; terminal handles belong to the server that issued them\n"
            "  --limit <n>            Maximum number of rows to return\n"
            "  --terminal <handle>  Runtime-issued terminal handle\n"
            "  --run\n"
            "  --full                 Print the full record Orca returned instead of the concise view\n"
            "\n"
            "Notes:\n"
            "  Rows preview each body in 200 characters and keep only payload ids; --full prints them whole.\n"
            "  With --json, result.messages[] uses from and optional to. The from field omits the dispatch: prefix. With --full --json, read from_handle and optional to_handle for the original handles.\n"
            "  Without --terminal or --run it lists every mailbox on this Orca. --run <run_id> keeps all mail in that Run, including mail to its workers; --terminal run:<run_id> keeps only the coordinator mailbox.\n"
        )

        self.assertIn(
            "Without a `failedStage` (such as\n  `runtime_unavailable`), do only what "
            "the CLI prints, including a rerun it\n  asks for.",
            guide_1_4_316,
        )

        class Runner:
            def __init__(self):
                self.calls = []

            def run(self, argv, timeout=None):
                self.calls.append(list(argv))
                outputs = {
                    ("--version",): "1.4.316\n",
                    ("skills", "get", "orchestration", "--environment", "local"): guide_1_4_316,
                    ("orchestration", "check", "--help"): check_help_1_4_316,
                    ("orchestration", "inbox", "--help"): inbox_help_1_4_316,
                    ("status", "--json", "--environment", "local"): json.dumps({
                        "ok": True,
                        "result": {"caller": {"orcaSessionId": "session-14316", "live": True}},
                    }),
                }
                value = outputs.get(tuple(argv[1:]))
                return {"returncode": 0 if value is not None else 1,
                        "stdout": value or "", "stderr": ""}

        migration = {"legacy_migration_complete": True, "migration_evidence_ref": "native"}
        for package in PACKAGES:
            spec = importlib.util.spec_from_file_location(
                "contract_1_4_316", ROOT / "skills" / package / "scripts" / "preflight.py"
            )
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            runner = Runner()
            env = {
                "ORCA_STRUCTURED_SESSION": "1",
                "ORCA_AGENT_SESSION_ID": "session-14316",
                "ORCA_ENVIRONMENT": "paired-remote",
            }
            with self.subTest(package=package), patch.dict(os.environ, env, clear=True):
                item = module._check_messaging({"messaging": migration}, runner)
                self.assertEqual(item["result"], "pass", item["note"])
                self.assertEqual(item["observed"]["semantic_basis"], "documented_contract")
                self.assertEqual(item["observed"]["session_source"], "live_structured_chat")
                self.assertEqual(item["observed"]["version"], "1.4.316")
                self.assertIn(["orca", "--version"], runner.calls)
                self.assertIn(["orca", "status", "--json", "--environment", "local"], runner.calls)
                self.assertIn(["orca", "orchestration", "check", "--help"], runner.calls)
                self.assertIn(["orca", "orchestration", "inbox", "--help"], runner.calls)

    def test_live_1_4_320_guide_and_help_wording_pass_without_human_override(self):
        """Captured Orca 1.4.320 guide/help phrasing must satisfy _check_messaging directly."""
        import importlib.util
        import json
        from unittest.mock import patch

        guide_1_4_320 = (
            "- If `worker-start` fails with a `failedStage`, do not rerun it; load\n"
            "  `references/recovery-and-cleanup.md`. Without a `failedStage` (such as\n"
            "  `runtime_unavailable`), do only what the CLI prints, including a rerun it\n"
            "  asks for.\n"
            "\n"
            "## When Orca wakes you\n"
            "\n"
            "- In a chat, each message arrives whole as its own message: act on it. A wake\n"
            "  that names a `check` command (a terminal, or one message too large for a chat\n"
            "  message) means run that command. Answer a `question` with\n"
            "  `ORCA orchestration reply --id <message_id> --body '<answer>'` when the answer\n"
            "  follows from the task or the user's instructions; otherwise ask the user first.\n"
            "  While you ask the user, keep the worker (the question's `from`) waiting with\n"
            "  `ORCA orchestration send --to dispatch:<dispatch_id> --thread-id <message_id> --subject 'Asking the user' --body '<what you asked>'`.\n"
            "- An `escalation` with `stopReason` means the worker stopped without\n"
            "  `worker_done`: for `lost`, inspect `worker-show` first — the original agent\n"
            "  may still be running, and `unverifiable` liveness does not authorize sending\n"
            "  mail or retrying (report the uncertainty instead); for `exited`, process exit\n"
            "  is confirmed — stop if needed, then retry it or tell the user; for other stop\n"
            "  reasons, steer it with `send`, stop and retry it, or tell the user.\n"
            "- A `worker_done` settles its Task; never mark a reported failure completed.\n"
            "- When every worker has settled, report to the user per Task: outcome,\n"
            "  evidence, open blockers.\n"
            "- Lost track? `ORCA orchestration inbox --terminal run:<run_id> --limit 50`\n"
            "  shows mail `check` already handled.\n"
            "\n"
            "Finished workers close on their own unless `worker-list` gives one a `next`; follow\n"
            "it. Kept-open workers, including new-workspace ones, stay open for the user.\n"
            "A closing worker also closes the setup terminal and startup tabs its start opened,\n"
            "and terminals it created without `--keep-open` (workers started before this version,\n"
            "or on a legacy paired host, have none); a failed setup stays open.\n"
            "`send` reopens a closed worker when you need it again.\n"
            "Start a worker in your workspace with `--keep-open` when the user will keep using\n"
            "its chat after it reports: they want to watch it or talk to it. To keep one already\n"
            "started, run\n"
            "`ORCA orchestration worker-keep-open --dispatch <dispatch_id>`.\n"
        )
        check_help_1_4_320 = (
            "orca orchestration check\n"
            "\n"
            "Usage: orca orchestration check [--terminal <handle>] [--run <run_id>] [--ack <delivery_id>] [--unread | --peek | --all] [--types <type,...>] [--format] [--wait] [--timeout-ms <n>] [--retry-request <id>] [--json]\n"
            "  default: return the bound Run's oldest unread FIFO batch and mark it handled.\n"
            "  --ack: optional; acknowledges a batch from an older Orca that does not mark it.\n"
            "  --peek: return only unread messages without marking them read.\n"
            "  --all: return recent messages for the handle; does not mark read.\n"
            "  --wait: block until a matching message arrives or --timeout-ms expires.\n"
            "          Emits JSON keepalive lines to stderr every 15s so the caller can\n"
            "          tell the process is alive. `_keepalive` is unrelated to heartbeat\n"
            "          messages; `_heartbeat` remains as a deprecated compatibility alias.\n"
            "          Filter with `jq \"select(._keepalive|not)\"` when merging streams.\n"
            "\n"
            "Options:\n"
            "  --retry-request <id>  Reissue an earlier request by its ID; replays its result instead of repeating it\n"
            "Notes:\n"
            "  A consuming check marks the batch it returns as handled, so the next check returns newer mail; no --ack is needed. "
            "If a check response was lost, rerun it with the --retry-request it printed to get the same batch. "
            "To find mail after losing context, run orca orchestration inbox --terminal <mailbox> --limit <n> --full and name the mailbox: "
            "run:<run_id> for a coordinator's bound Run, or dispatch:<dispatch_id> for a worker, including mail it read before it bound a helper Run.\n"
        )
        inbox_help_1_4_320 = (
            "orca orchestration inbox\n"
            "\n"
            "Usage: orca orchestration inbox [--limit <n>] [--terminal <handle>] [--run <run_id>] [--full] [--json]\n"
            "\n"
            "Options:\n"
            "  --pairing-code <code>  Run against a remote Orca server using an orca://pair?... code\n"
            "  --environment <selector> Run against a saved paired Orca server (id or name), a WSL host it relays (the `relayed-wsl:` selector `orca host list --include-wsl` prints), or `local` for this machine's own Orca over ORCA_ENVIRONMENT/ORCA_PAIRING_CODE; terminal handles belong to the server that issued them\n"
            "  --limit <n>            Maximum number of rows to return\n"
            "  --terminal <handle>  Runtime-issued terminal handle\n"
            "  --run\n"
            "  --full                 Print the full record Orca returned instead of the concise view\n"
            "\n"
            "Notes:\n"
            "  Rows preview each body in 200 characters and keep only payload ids; --full prints them whole.\n"
            "  With --json, result.messages[] uses from and optional to. The from field omits the dispatch: prefix. With --full --json, read from_handle and optional to_handle for the original handles.\n"
            "  Without --terminal or --run it lists every mailbox on this Orca. --run <run_id> keeps all mail in that Run, including mail to its workers; --terminal run:<run_id> keeps only the coordinator mailbox.\n"
        )
        worker_start_help_1_4_320 = (
            "  New worktrees use agent-first creation; without --setup, setup runs only when "
            "the project runs it by default, and setup that includes shared orca.yaml commands "
            "is skipped until they are approved for the repository (approve them in Orca or "
            "pass --setup run). Repository start-immediately runs setup beside the agent; "
            "wait-for-setup gates agent readiness and task input.\n"
        )
        worker_release_help_1_4_320 = (
            "  Clears a Keep open the user chose in the app only when Orca confirms that the "
            "worker's process exited and its worktree was deleted; otherwise the worker stays kept.\n"
        )

        self.assertIn(
            "setup that includes shared orca.yaml commands is skipped until they are "
            "approved for the repository (approve them in Orca or pass --setup run).",
            worker_start_help_1_4_320,
        )
        self.assertIn(
            "Clears a Keep open the user chose in the app only when Orca confirms that the "
            "worker's process exited and its worktree was deleted; otherwise the worker stays kept.",
            worker_release_help_1_4_320,
        )

        class Runner:
            def __init__(self):
                self.calls = []

            def run(self, argv, timeout=None):
                self.calls.append(list(argv))
                outputs = {
                    ("--version",): "1.4.320\n",
                    ("skills", "get", "orchestration", "--environment", "local"): guide_1_4_320,
                    ("orchestration", "check", "--help"): check_help_1_4_320,
                    ("orchestration", "inbox", "--help"): inbox_help_1_4_320,
                    ("status", "--json", "--environment", "local"): json.dumps({
                        "ok": True,
                        "result": {"caller": {"orcaSessionId": "session-14320", "live": True}},
                    }),
                }
                value = outputs.get(tuple(argv[1:]))
                return {"returncode": 0 if value is not None else 1,
                        "stdout": value or "", "stderr": ""}

        migration = {"legacy_migration_complete": True, "migration_evidence_ref": "native"}
        for package in PACKAGES:
            spec = importlib.util.spec_from_file_location(
                "contract_1_4_320", ROOT / "skills" / package / "scripts" / "preflight.py"
            )
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            runner = Runner()
            env = {
                "ORCA_STRUCTURED_SESSION": "1",
                "ORCA_AGENT_SESSION_ID": "session-14320",
                "ORCA_ENVIRONMENT": "paired-remote",
            }
            with self.subTest(package=package), patch.dict(os.environ, env, clear=True):
                item = module._check_messaging({"messaging": migration}, runner)
                self.assertEqual(item["result"], "pass", item["note"])
                self.assertEqual(item["observed"]["semantic_basis"], "documented_contract")
                self.assertEqual(item["observed"]["session_source"], "live_structured_chat")
                self.assertEqual(item["observed"]["version"], "1.4.320")
                self.assertIn(["orca", "--version"], runner.calls)
                self.assertIn(["orca", "status", "--json", "--environment", "local"], runner.calls)
                self.assertIn(["orca", "orchestration", "check", "--help"], runner.calls)
                self.assertIn(["orca", "orchestration", "inbox", "--help"], runner.calls)

    def test_live_1_4_327_guide_and_help_wording_pass_without_human_override(self):
        """Captured Orca 1.4.327 wording must satisfy _check_messaging directly."""
        import importlib.util
        import json
        from unittest.mock import patch

        guide_1_4_327 = """\
## When Orca wakes you

- In a chat, each message arrives whole as its own message: act on it. A wake
  that names a `check` command (a terminal, or one message too large for a chat
  message) means run that command. Answer a `question` with
  `ORCA orchestration reply --id <message_id> --body '<answer>'` when the answer
  follows from the task or the user's instructions; otherwise ask the user first.
  While you ask the user, keep the worker (the question's `from`) waiting with
  `ORCA orchestration send --to dispatch:<dispatch_id> --thread-id <message_id> --subject 'Asking the user' --body '<what you asked>'`.
- An `escalation` with `stopReason` means the worker stopped without
  `worker_done`: for `lost`, inspect `worker-show` first — the original agent
  may still be running, and `unverifiable` liveness does not authorize sending
  mail or retrying (report the uncertainty instead); for `exited`, process exit
  is confirmed — stop if needed, then retry it or tell the user; for other stop
  reasons, steer it with `send`, stop and retry it, or tell the user. With
  `closedBy: user`, do not start it again unless the user asks.
- A `worker_done` settles its Task; never mark a reported failure completed.
- When every worker has settled, report to the user per Task: outcome,
  evidence, open blockers.
- Lost track? `ORCA orchestration inbox --terminal run:<run_id> --limit 50`
  shows mail `check` already handled; add `--pending-questions` for worker
  questions no one has answered.
"""
        check_help_1_4_327 = """\
orca orchestration check

Usage: orca orchestration check [--terminal <handle>] [--run <run_id>] [--dispatch <dispatch_id>] [--ack <delivery_id>] [--unread | --peek | --all] [--types <type,...>] [--format] [--wait] [--timeout-ms <n>] [--retry-request <id>] [--json]
  default: return the bound Run's next batch of unread mail and mark it handled.
           Urgent mail fills the batch first, then high, then normal, oldest first
           within each; the batch is listed in arrival order.
  --ack: optional; acknowledges a batch from an older Orca that does not mark it.
  --peek: return only unread messages without marking them read.
  --all: return recent messages for the handle; does not mark read.
  --wait: block until a matching message arrives or --timeout-ms expires.
          Emits JSON keepalive lines to stderr every 15s so the caller can
          tell the process is alive. `_keepalive` is unrelated to heartbeat
          messages; `_heartbeat` remains as a deprecated compatibility alias.
          Filter with `jq "select(._keepalive|not)"` when merging streams.

Check this agent's messages

Options:
  --help                 Show this help message
  --json                 Emit machine-readable JSON
  --pairing-code <code>  Run against a remote Orca server using an orca://pair?... code
  --environment <selector> Run against a saved paired Orca server (id or name), a WSL host it relays (the `relayed-wsl:` selector `orca host list --include-wsl` prints), or `local` for this machine's own Orca over ORCA_ENVIRONMENT/ORCA_PAIRING_CODE; terminal handles belong to the server that issued them
  --terminal <handle>  Runtime-issued terminal handle
  --run
  --dispatch
  --ack
  --unread
  --peek
  --all
  --types
  --format               Also render the returned rows as local text
  --wait
  --timeout-ms <ms>     Maximum wait time before timing out
  --retry-request <id>  Reissue an earlier request by its ID; replays its result instead of repeating it
  --full                 Print the full record Orca returned instead of the concise view

Notes:
  Valid --types values: status, dispatch, worker_done, merge_ready, escalation, handoff, decision_gate, question, heartbeat.
  On Windows PowerShell, quote comma-separated type filters, e.g. --types "worker_done,escalation".
  --types is the wake condition for --wait; a returned Delivery is always the whole batch, so it is never filtered by type. Without --wait it has no effect on consuming checks. Only --peek and --all filter their rows.
  --format renders the returned rows as local text only; it never writes to another terminal.
  A consuming check marks the batch it returns as handled, so the next check returns mail still unread; no --ack is needed. That mail can be older than the last batch: with 50 normal messages and then one urgent in a Run or Dispatch mailbox, the first check returns normal 1-49 and the urgent one, and the next returns normal 50. Several --wait calls may wait on one inbox; waiting reserves nothing, listeners woken by the same arrival get the same Delivery, and --ack of a handled Delivery is a no-op. Consuming checks belong to the agent itself. A script that only watches the inbox must use --peek (including --peek --wait) and must never --ack, or it takes mail the agent never sees. If a check response was lost, rerun it with the --retry-request it printed to get the same batch. To find mail after losing context, run orca orchestration inbox --terminal <mailbox> --limit <n> --full and name the mailbox: run:<run_id> for a coordinator's bound Run, or dispatch:<dispatch_id> for a worker, including mail it read before it bound a helper Run.
  A worker that bound a helper Run still reads its live parent Dispatch with --dispatch <dispatch_id>. --dispatch and --run together are rejected. Do not pass dispatch:<id> as --terminal; that replaces the caller handle.
"""
        inbox_help_1_4_327 = """\
orca orchestration inbox

Usage: orca orchestration inbox [--limit <n>] [--terminal <handle>] [--run <run_id>] [--pending-questions] [--full] [--json]

Show messages across (or for) recipients

Options:
  --help                 Show this help message
  --json                 Emit machine-readable JSON
  --pairing-code <code>  Run against a remote Orca server using an orca://pair?... code
  --environment <selector> Run against a saved paired Orca server (id or name), a WSL host it relays (the `relayed-wsl:` selector `orca host list --include-wsl` prints), or `local` for this machine's own Orca over ORCA_ENVIRONMENT/ORCA_PAIRING_CODE; terminal handles belong to the server that issued them
  --limit <n>            Maximum number of rows to return
  --terminal <handle>  Runtime-issued terminal handle
  --run
  --pending-questions
  --full                 Print the full record Orca returned instead of the concise view

Notes:
  Rows preview each body in 200 characters and keep only payload ids; --full prints them whole.
  With --json, result.messages[] uses from, optional to, and boolean handled. The from field omits the dispatch: prefix. With --full --json, read from_handle, optional to_handle, and SQLite integer read (0 or 1).
  Without --terminal or --run it lists every mailbox on this Orca. --run <run_id> keeps all mail in that Run, including mail to its workers; --terminal run:<run_id> keeps only the coordinator mailbox.
  --pending-questions keeps worker questions no one has answered, even after a check handled them. A worker question shows questionStatus (pending, answered or closed); askerTold means its worker was already told to decide itself, and a pending one still takes your reply.
"""

        self.assertNotIn("fifo", check_help_1_4_327.lower())
        self.assertIn("oldest first", check_help_1_4_327.lower())
        self.assertIn("--dispatch", check_help_1_4_327)
        self.assertIn("--pending-questions", inbox_help_1_4_327)
        self.assertIn("boolean handled", inbox_help_1_4_327)

        class Runner:
            def __init__(self, check_help=check_help_1_4_327):
                self.calls = []
                self.check_help = check_help

            def run(self, argv, timeout=None):
                self.calls.append(list(argv))
                outputs = {
                    ("--version",): "1.4.327\n",
                    ("skills", "get", "orchestration", "--environment", "local"): guide_1_4_327,
                    ("orchestration", "check", "--help"): self.check_help,
                    ("orchestration", "inbox", "--help"): inbox_help_1_4_327,
                    ("status", "--json", "--environment", "local"): json.dumps({
                        "ok": True,
                        "result": {"caller": {"orcaSessionId": "session-14327", "live": True}},
                    }),
                }
                value = outputs.get(tuple(argv[1:]))
                return {"returncode": 0 if value is not None else 1,
                        "stdout": value or "", "stderr": ""}

        migration = {"legacy_migration_complete": True, "migration_evidence_ref": "native"}
        for package in PACKAGES:
            spec = importlib.util.spec_from_file_location(
                "contract_1_4_327", ROOT / "skills" / package / "scripts" / "preflight.py"
            )
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            with self.subTest(package=package):
                self.assertTrue(module._messaging_contract_known(
                    module._collapse(guide_1_4_327).lower(),
                    module._collapse(check_help_1_4_327).lower(),
                ))

                negations = (
                    check_help_1_4_327.replace(
                        "           Urgent mail fills the batch first, then high, then normal, oldest first\n"
                        "           within each; the batch is listed in arrival order.\n",
                        "           Urgent mail is not prioritized and priority order is never guaranteed;\n"
                        "           the batch is listed in arrival order.\n",
                    ),
                    check_help_1_4_327.replace(
                        "           Urgent mail fills the batch first, then high, then normal, oldest first\n"
                        "           within each; the batch is listed in arrival order.\n",
                        "           This CLI does not support urgent-first priority ordering.\n"
                        "           It still returns unread batches oldest first in arrival order.\n",
                    ),
                    check_help_1_4_327.replace(
                        "           Urgent mail fills the batch first, then high, then normal, oldest first\n"
                        "           within each; the batch is listed in arrival order.\n",
                        "           The oldest-first priority order is not guaranteed.\n"
                        "           Unread mail is still returned and marked handled as a batch.\n",
                    ),
                    check_help_1_4_327.replace(
                        "           Urgent mail fills the batch first, then high, then normal, oldest first\n"
                        "           within each; the batch is listed in arrival order.\n",
                        "           Urgent mail no longer fills the batch first; unread mail is\n"
                        "           returned in arrival order and marked handled.\n",
                    ),
                    check_help_1_4_327.replace(
                        "           Urgent mail fills the batch first, then high, then normal, oldest first\n"
                        "           within each; the batch is listed in arrival order.\n",
                        "           Priority order was removed; unread mail is returned in arrival\n"
                        "           order as a handled batch.\n",
                    ),
                    check_help_1_4_327.replace(
                        "           Urgent mail fills the batch first, then high, then normal, oldest first\n"
                        "           within each; the batch is listed in arrival order.\n",
                        "           Oldest-first priority ordering was discontinued; unread mail is\n"
                        "           returned in arrival order as a handled batch.\n",
                    ),
                    check_help_1_4_327.replace(
                        "           Urgent mail fills the batch first, then high, then normal, oldest first\n"
                        "           within each; the batch is listed in arrival order.\n",
                        "           Priority order is deprecated and ignored; unread mail is returned\n"
                        "           in arrival order as a handled batch.\n",
                    ),
                )
                for negated in negations:
                    collapsed = module._collapse(negated).lower()
                    self.assertTrue(module._ordering_negation(collapsed))
                    self.assertEqual(module._handled_negation(collapsed), "")
                    self.assertFalse(module._messaging_contract_known(
                        module._collapse(guide_1_4_327).lower(), collapsed))

                unrelated = check_help_1_4_327.replace(
                    "           Urgent mail fills the batch first, then high, then normal, oldest first\n"
                    "           within each; the batch is listed in arrival order.\n",
                    "           The notification has a priority field; return unread mail as a\n"
                    "           batch and mark it handled.\n",
                )
                collapsed_unrelated = module._collapse(unrelated).lower()
                self.assertEqual(module._ordering_negation(collapsed_unrelated), "")
                self.assertFalse(module._messaging_contract_known(
                    module._collapse(guide_1_4_327).lower(), collapsed_unrelated))

                runner = Runner()
                env = {
                    "ORCA_STRUCTURED_SESSION": "1",
                    "ORCA_AGENT_SESSION_ID": "session-14327",
                    "ORCA_ENVIRONMENT": "paired-remote",
                }
                with patch.dict(os.environ, env, clear=True):
                    item = module._check_messaging({"messaging": migration}, runner)
                self.assertEqual(item["result"], "pass", item["note"])
                self.assertEqual(item["observed"]["semantic_basis"], "documented_contract")
                self.assertEqual(item["observed"]["version"], "1.4.327")
                self.assertEqual(item["observed"]["session_source"], "live_structured_chat")
                self.assertEqual(item["observed"]["reviewed_by"], "")
                self.assertEqual(item["observed"]["review_evidence_ref"], "")

                rejected = module._check_messaging(
                    {"messaging": migration}, Runner(negations[0]))
                self.assertEqual(rejected["result"], "fail")
                self.assertEqual(rejected["observed"]["semantic_basis"], "unknown")
                self.assertTrue(rejected["observed"]["ordering_negation"])
                self.assertEqual(rejected["observed"]["reviewed_by"], "")

    def test_local_environment_flag_injected_only_when_remote_env_is_set(self):
        """Scripts must pin --environment local only when ORCA_ENVIRONMENT/ORCA_PAIRING_CODE is non-empty."""
        import importlib.util
        import json
        from unittest.mock import patch

        def load_script(package, filename):
            spec = importlib.util.spec_from_file_location(
                f"env_test_{package}_{filename}",
                ROOT / "skills" / package / "scripts" / filename,
            )
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod

        for package in PACKAGES:
            with self.subTest(package=package):
                common = load_script(package, "_common.py")
                health = load_script(package, "health.py")
                closeout = load_script(package, "closeout.py")
                ledger = load_script(package, "ledger.py")
                visual = load_script(package, "visual-evidence.py")
                preflight = load_script(package, "preflight.py")

                for blank_env in ({}, {"ORCA_ENVIRONMENT": "  ", "ORCA_PAIRING_CODE": ""}):
                    with patch.dict(os.environ, blank_env, clear=True):
                        self.assertEqual(
                            common.with_local_environment(["orca", "status", "--json"]),
                            ["orca", "status", "--json"],
                        )
                        self.assertEqual(
                            visual.shot_command("orca", "/tmp/p", {
                                "panel": None, "scenario": "ready", "act": None,
                                "width": None, "theme": None, "out": "/tmp/out.png",
                            }),
                            ["orca", "plugin", "shot", "/tmp/p", "--scenario", "ready", "--out", "/tmp/out.png", "--json"],
                        )

                for remote_env in ({"ORCA_ENVIRONMENT": "studio-mac"}, {"ORCA_PAIRING_CODE": "orca://pair?id=1"}):
                    with patch.dict(os.environ, remote_env, clear=True):
                        self.assertEqual(common.with_local_environment(["orca", "--version"]), ["orca", "--version"])
                        self.assertEqual(
                            common.with_local_environment(["orca", "agent", "hooks", "status", "--json"]),
                            ["orca", "agent", "hooks", "status", "--json"],
                        )
                        self.assertEqual(
                            common.with_local_environment(["orca", "orchestration", "worker-list", "--on", "srv", "--environment", "srv"]),
                            ["orca", "orchestration", "worker-list", "--on", "srv", "--environment", "srv"],
                        )

                        seen_health = []
                        health._orca_json(
                            "orca", ["orchestration", "worker-list", "--run", "RUN_1", "--json"],
                            runner=lambda cmd: seen_health.append(cmd) or {"returncode": 0, "stdout": json.dumps({"ok": True, "result": {}})},
                        )
                        self.assertEqual(
                            seen_health,
                            [["orca", "orchestration", "worker-list", "--run", "RUN_1", "--json", "--environment", "local"]],
                        )

                        seen_closeout = []
                        closeout._collect_workers(
                            "RUN_1", "orca",
                            lambda cmd: seen_closeout.append(cmd) or {"returncode": 0, "stdout": json.dumps({"ok": True, "result": {"workers": []}})},
                        )
                        self.assertEqual(
                            seen_closeout,
                            [["orca", "orchestration", "worker-list", "--run", "RUN_1", "--include-remote", "--json", "--environment", "local"]],
                        )

                        seen_preflight = []
                        class FakePreflightRunner:
                            def run(self, argv, timeout=None):
                                seen_preflight.append(list(argv))
                                return {"returncode": 0, "stdout": json.dumps({"ok": True, "result": {}}), "stderr": ""}
                        preflight._check_status(FakePreflightRunner())
                        preflight._run(FakePreflightRunner(), ["orca", "agent", "hooks", "status", "--json"])
                        self.assertEqual(
                            seen_preflight,
                            [
                                ["orca", "status", "--json", "--environment", "local"],
                                ["orca", "agent", "hooks", "status", "--json"],
                            ],
                        )

                        self.assertEqual(
                            visual.shot_command("orca", "/tmp/p", {
                                "panel": None, "scenario": "ready", "act": None,
                                "width": None, "theme": None, "out": "/tmp/out.png",
                            }),
                            ["orca", "plugin", "shot", "/tmp/p", "--scenario", "ready", "--out", "/tmp/out.png", "--json", "--environment", "local"],
                        )

                        seen_ledger = []
                        with patch.object(ledger.subprocess, "run", side_effect=lambda cmd, **kw: seen_ledger.append(cmd) or type("R", (), {"returncode": 0, "stdout": json.dumps({"ok": True, "result": {}}), "stderr": ""})()):
                            ledger.LiveAuthority(orca_cli="orca")._call(["orchestration", "task-list", "--run", "RUN_1", "--json"])
                        self.assertEqual(
                            seen_ledger,
                            [["orca", "orchestration", "task-list", "--run", "RUN_1", "--json", "--environment", "local"]],
                        )
