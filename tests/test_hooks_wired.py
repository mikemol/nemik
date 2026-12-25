# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""Operator 2026-10-04: mtools' two context hooks (inbound-asks, nemik-check) are wired here.

The hooks are nemik's own dependency (the vendored mikemol-hooks wheel, installed in the built
venv), armed in .claude/settings.json on SessionStart and UserPromptSubmit exactly as mtools'
hooks README prescribes. Wiring is only as good as what it runs, so the test also runs each hook.
"""

import json
from pathlib import Path

import installed
from mikemol.procrun.proc import capture

ROOT = Path(__file__).parents[1]
HOOKS = ["mikemol-hook-inbound-asks", "mikemol-hook-nemik-check"]
EVENTS = ["SessionStart", "UserPromptSubmit"]
BIN = '"$CLAUDE_PROJECT_DIR/.venv/bin/'
# nemik:W3148: what the nemik-check hook's detached refresh runs, each named before the command
NAMED = f'NEMIK_CHECK={BIN}nemik-check" MIKEMOL_FENCE={BIN}mikemol-fence" '


def spellings(hook: str) -> list[str]:
    """Give the exact commands that wire a hook.

    Returns:
        The hook's quoted path, and for nemik-check also the one that names its reader and fence.

    """
    bare = f'{BIN}{hook}"'
    return [bare, NAMED + bare] if hook == "mikemol-hook-nemik-check" else [bare]


def test_settings_wire_both_hooks_on_both_events() -> None:
    """Settings wire both hooks on both events."""
    doc: dict[str, dict[str, list[dict[str, list[dict[str, str]]]]]] = json.loads(
        (ROOT / ".claude" / "settings.json").read_text()
    )
    settings = doc["hooks"]
    for event in EVENTS:
        cmds = [
            h["command"]
            for group in settings[event]
            for h in group["hooks"]
            if h["type"] == "command"
        ]
        for hook in HOOKS:
            wired = [cmd for cmd in cmds if cmd in spellings(hook)]
            assert len(wired) == 1, (event, hook, cmds)


def test_each_wired_hook_and_what_it_runs_is_installed_in_the_built_venv() -> None:
    """Each wired hook, and the check and the fence the refresh runs, is in the built venv."""
    for name in [*HOOKS, "nemik-check", "mikemol-fence"]:
        assert (installed.bin_env()[0] / name).exists(), name


def test_a_hook_run_with_a_session_start_payload_exits_zero(tmp_path: Path) -> None:
    """Both hooks never refuse: a SessionStart for a repo with no queue is silent, exit 0."""
    env = {
        **installed.bin_env()[1],
        "CLAUDE_PROJECT_DIR": str(tmp_path),
        "TMPDIR": str(tmp_path),
        # the nemik-check hook's stored result: never the one the host's sessions read
        "XDG_STATE_HOME": str(tmp_path),
    }
    payload2: dict[str, object] = {
        "hook_event_name": "SessionStart",
        "session_id": "t",
        "cwd": str(tmp_path),
    }
    payload = json.dumps(payload2)
    for hook in HOOKS:
        r = capture(installed.script(hook), env=env, timeout=90, input_text=payload)
        assert r.returncode == 0, (hook, r.stderr[-300:])
