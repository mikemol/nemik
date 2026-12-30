# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""Operator 2026-10-04: mtools' two context hooks (inbound-asks, nemik-check) are wired here.

They are armed in .claude/settings.json on SessionStart and UserPromptSubmit. Wiring is only as
good as what it runs, so the test also runs each hook, from the built venv, which holds the
vendored wheel that the pinned install is made from.

nemik:W3342, operator 2026-12-30: "all hooks should run from the pinned install".
"""

import json
from pathlib import Path

import installed
from mikemol.procrun.proc import capture

ROOT = Path(__file__).parents[1]
HOOKS = ["mikemol-hook-inbound-asks", "mikemol-hook-nemik-check"]
EVENTS = ["SessionStart", "UserPromptSubmit"]
LIVE = "$HOME/.local/share/luthen-tools/live/nemik/bin"
# what a hook has to find beside itself: nemik-inbound on the path, and for nemik-check's detached
# refresh (nemik:W3148) its reader and the fence it runs in
NAMED = {
    "mikemol-hook-inbound-asks": f'PATH="{LIVE}:$PATH" ',
    "mikemol-hook-nemik-check": (
        f'NEMIK_CHECK="{LIVE}/nemik-check" MIKEMOL_FENCE="{LIVE}/mikemol-fence" '
    ),
}
# luthen renders the heartbeat into this file, and moves it (luthen-observability:W4885)
BEAT = "mikemol.hooks.beat"
OWN_HOOKS = 11


def _commands(events: list[str]) -> list[str]:
    """Read the hook commands of some events, or of every event when none is named.

    Returns:
        The commands, in the file's order.

    """
    doc: dict[str, dict[str, list[dict[str, list[dict[str, str]]]]]] = json.loads(
        (ROOT / ".claude" / "settings.json").read_text()
    )
    return [
        h["command"]
        for event, groups in doc["hooks"].items()
        if not events or event in events
        for group in groups
        for h in group["hooks"]
        if h["type"] == "command"
    ]


def test_settings_wire_both_hooks_on_both_events() -> None:
    """Settings wire both hooks on both events, each with what it has to find."""
    for event in EVENTS:
        wired = [f'{NAMED[hook]}"{LIVE}/{hook}"' for hook in HOOKS]
        assert _commands([event]) == wired, event


def test_every_hook_but_the_beat_starts_from_the_pinned_install() -> None:
    """MUTANT: one hook put back to the checkout's .venv is given here."""
    own = [cmd for cmd in _commands([]) if "beat" not in cmd]
    assert len(own) == OWN_HOOKS
    assert [cmd for cmd in own if f'"{LIVE}/mikemol-hook-' not in cmd] == []
    assert [cmd for cmd in own if "CLAUDE_PROJECT_DIR" in cmd] == []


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
