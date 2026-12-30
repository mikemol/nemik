# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W504: the pod keeps luthen-observability's constraints and names real commands.

nemik is shipped as snapshots: a builder container publishes into a shared volume and
a server container only serves it (W500). luthen-observability deploys it and agreed
that shape on four conditions, each a test here, so a later edit that breaks one fails
in the repo and not in the cluster. The commands the manifest runs are held to the real
command lines, so a flag renamed in the tool cannot leave the pod crash-looping.
"""

from pathlib import Path
from typing import TypedDict

import installed
import pytest
import yaml
from mikemol.procrun.proc import capture

from nemik import staticserve

ROOT = Path(__file__).resolve().parents[1]
DEPLOYMENT = ROOT / "deploy" / "deployment.yaml"
TENANT_QUOTA_MI = 5 * 1024  # luthen's namespace quota on limits.memory (5Gi)
# nemik:W3303: one published snapshot, measured 2026-12-29 (77 on 2026-10-26, W1087), and its growth
SNAPSHOT_MI = 171
SNAPSHOT_GROWTH_MI = 1.91  # a day: 3.62 bytes for each of the queues' 0.55 MB a day
DAYS_TO_HOLD = 120
SNAPSHOTS_AT_PEAK = 5  # the three kept, the one being written, and a stray one


def _put(path: Path, body: str) -> None:
    """Write an executable shell file."""
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def _next_pass(tmp: Path, publish: str, seconds: int, withheld: int) -> int:
    """Run the real loop to the start of its second pass; its commands and clock are stand-ins.

    What nemik-exports --unstamped prints is tested in tests/test_exportcli.py; here it is a line
    that changes when a card is withheld. With a file `old-image` in `tmp` it knows no such flag.

    Args:
        tmp: An empty directory for the stand-ins and the snapshots.
        publish: What the stand-in for nemik-serve does, in the snapshots directory.
        seconds: How long the first pass takes by the stand-in clock.
        withheld: The second at which the list withholds one more card.

    Returns:
        The seconds from the start of the first pass to that of the second.

    """
    builder = _containers()["builder"]
    named = {v["name"]: v.get("value", "") for v in builder["env"]}
    tools, srv = tmp / "bin", tmp / "srv"
    tools.mkdir()
    srv.mkdir()
    (srv / "current").symlink_to("snap-1")
    _put(tools / "date", f"cat '{tmp}/now'")
    _put(tools / "step", f"now=$(($(cat '{tmp}/now') + $1))\necho $now >'{tmp}/now'")
    _put(tools / "sleep", "exec step $1")
    _put(tools / "nemik-serve", f"step {seconds}\ncd '{srv}' || exit 9\n{publish}")
    _put(
        tools / "nemik-exports",
        "case $* in *--unstamped)\n"
        f"  if [ -e '{tmp}/old-image' ]; then exit 2; fi\n"
        f"  if [ $(cat '{tmp}/now') -ge {withheld} ]; then echo a:W1; else echo none; fi\n"
        "  exit 0 ;;\nesac\n"
        f"if [ -e '{tmp}/again' ]; then kill $PPID; fi\necho >'{tmp}/again'",
    )
    script = "\n".join(builder["args"])
    script = script.replace("/app/.venv/bin", str(tools)).replace("/srv", str(srv))
    env = {
        "PATH": f"{tools}:/usr/bin:/bin",
        "BUILD_INTERVAL_S": named["BUILD_INTERVAL_S"],
    }
    (tmp / "now").write_text("0", encoding="utf-8")
    capture([str(tools / "step"), "0"], env=env)
    capture(["sh", "-c", script], env=env)
    return int((tmp / "now").read_text(encoding="utf-8"))


FLIP = "ln -sfn snap-2 current"
NEVER = 9999


@pytest.mark.parametrize(
    ("publish", "seconds", "withheld", "began"),
    [
        (":", 1, NEVER, 31),
        (FLIP, 235, NEVER, 625),
        (FLIP, 40, NEVER, 610),
        (FLIP, 1036, NEVER, 1066),
        ("exit 1", 2, NEVER, 32),
        ("exit 1", 300, NEVER, 600),
        (FLIP, 235, 100, 265),
        (FLIP, 235, 300, 325),
    ],
)
def test_a_build_starts_an_interval_after_the_one_before_it(
    publish: str, seconds: int, withheld: int, began: int, tmp_path: Path
) -> None:
    """nemik:W3316: a build waits out the interval, unless the withheld list changes.

    A pass that built nothing looks again in 30 s, and so does one that was refused at once (a
    stopped producer's list). A build that failed after minutes of work waits, or it would be a
    builder that never rests. A card withheld during the build or after it is not left on the page
    for the rest of the interval, and a new as_of alone starts nothing.
    """
    assert _next_pass(tmp_path, publish, seconds, withheld) == began


def test_a_list_that_cannot_be_read_holds_no_build_back(tmp_path: Path) -> None:
    """nemik:W3316: the manifest can reach a pod before the image whose tool has --unstamped.

    MUTANT: two failed readings that are alike read as no change, and a card withheld meanwhile
    stays on the page for the rest of the interval.
    """
    (tmp_path / "old-image").touch()
    assert _next_pass(tmp_path, FLIP, 235, NEVER) == 235 + 30


class Mount(TypedDict, total=False):
    """A volumeMounts entry of a container."""

    name: str
    mountPath: str
    readOnly: bool


class Port(TypedDict, total=False):
    """A ports entry of a container."""

    containerPort: int


class HttpGet(TypedDict, total=False):
    """The httpGet of a probe."""

    path: str


class Probe(TypedDict, total=False):
    """A liveness or readiness probe."""

    httpGet: HttpGet


class Quantities(TypedDict, total=False):
    """A requests or limits table."""

    cpu: str
    memory: str


class Resources(TypedDict, total=False):
    """The resources of a container."""

    requests: Quantities
    limits: Quantities


class Capabilities(TypedDict, total=False):
    """The capabilities of a securityContext."""

    drop: list[str]


class SecurityContext(TypedDict, total=False):
    """The securityContext of a container."""

    allowPrivilegeEscalation: bool
    readOnlyRootFilesystem: bool
    capabilities: Capabilities


class Variable(TypedDict, total=False):
    """An env entry of a container; one with a valueFrom has no value."""

    name: str
    value: str


class Container(TypedDict, total=False):
    """A container of the pod, as far as these tests read it."""

    env: list[Variable]
    name: str
    command: list[str]
    args: list[str]
    ports: list[Port]
    volumeMounts: list[Mount]
    resources: Resources
    livenessProbe: Probe
    readinessProbe: Probe
    securityContext: SecurityContext


class EmptyDir(TypedDict, total=False):
    """The emptyDir of a volume."""

    medium: str
    sizeLimit: str


class Volume(TypedDict, total=False):
    """A volume of the pod."""

    name: str
    emptyDir: EmptyDir


class PodSpec(TypedDict, total=False):
    """The pod spec."""

    containers: list[Container]
    initContainers: list[Container]
    volumes: list[Volume]


class Template(TypedDict, total=False):
    """The pod template."""

    spec: PodSpec


class RollingUpdate(TypedDict, total=False):
    """The rolling update bounds of a deployment strategy."""

    maxSurge: int
    maxUnavailable: int


class Strategy(TypedDict, total=False):
    """The rollout strategy of a deployment."""

    type: str
    rollingUpdate: RollingUpdate


class DeploymentSpec(TypedDict, total=False):
    """The deployment spec."""

    replicas: int
    strategy: Strategy
    template: Template


class Deployment(TypedDict, total=False):
    """deploy/deployment.yaml."""

    spec: DeploymentSpec


def _spec() -> Deployment:
    doc: Deployment = yaml.safe_load(DEPLOYMENT.read_text())
    return doc


def _pod() -> PodSpec:
    return _spec()["spec"]["template"]["spec"]


def _containers() -> dict[str, Container]:
    return {c["name"]: c for c in _pod()["containers"]}


def _mi(quantity: str) -> float:
    units = {"Ki": 1 / 1024, "Mi": 1, "Gi": 1024}
    for suffix, factor in units.items():
        if quantity.endswith(suffix):
            return float(quantity.removesuffix(suffix)) * factor
    message = f"unrecognised memory quantity {quantity!r}"
    raise AssertionError(message)


def _mounts(container: Container) -> dict[str, Mount]:
    return {m["name"]: m for m in container["volumeMounts"]}


def test_the_pod_is_a_builder_and_a_server() -> None:
    """The pod has exactly the two containers luthen's workloads row names."""
    assert set(_containers()) == {"server", "builder"}


def test_the_snapshot_volume_is_disk_backed_with_a_size_limit() -> None:
    """(a) Published files are not charged to a container's memory."""
    volumes = {v["name"]: v for v in _pod()["volumes"]}
    empty = volumes["snapshots"]["emptyDir"]
    assert "medium" not in empty, "a Memory emptyDir would charge container memory"
    assert empty.get("sizeLimit"), "the snapshot volume has no declared size limit"


def test_the_snapshot_volume_holds_every_snapshot_a_build_has_at_its_peak() -> None:
    """And holds them as they will be in some months: 512Mi fitted in October, and then evicted."""
    volumes = {v["name"]: v for v in _pod()["volumes"]}
    declared = _mi(volumes["snapshots"]["emptyDir"]["sizeLimit"])
    grown = SNAPSHOT_MI + SNAPSHOT_GROWTH_MI * DAYS_TO_HOLD
    assert declared >= grown * SNAPSHOTS_AT_PEAK


def test_the_builder_has_a_cpu_limit_and_memory_bounds() -> None:
    """(b) The builder is bounded and loops the publish verb (tests/test_publish.py)."""
    builder = _containers()["builder"]["resources"]
    assert builder["limits"]["cpu"], "no cpu limit on the builder"
    assert _mi(builder["requests"]["memory"]) <= _mi(builder["limits"]["memory"])
    command = " ".join(_containers()["builder"]["args"])
    assert "--publish /srv" in command
    assert "nemik-serve" in command


def test_the_builder_names_its_scratch_directory_on_a_volume_it_can_write() -> None:
    """nemik:W3297: nemik guesses no temp directory, and the root file system is read only."""
    builder = _containers()["builder"]
    named = {v["name"]: v.get("value", "") for v in builder["env"]}
    assert named["TMPDIR"] == _mounts(builder)["tmp"]["mountPath"]
    assert not _mounts(builder)["tmp"].get("readOnly")


def test_the_servers_probes_do_not_depend_on_the_builder() -> None:
    """(c) A stale snapshot that is served beats a restart."""
    server, builder = _containers()["server"], _containers()["builder"]
    assert server["livenessProbe"]["httpGet"]["path"] == "/healthz"
    assert server["readinessProbe"]["httpGet"]["path"] == "/metrics"
    assert "livenessProbe" not in builder
    assert "readinessProbe" not in builder


def test_the_servers_command_line_is_one_the_tool_accepts() -> None:
    """The server's argv parses under nemik-static's own parser."""
    server = _containers()["server"]
    assert server["command"] == ["/app/.venv/bin/nemik-static"]
    args = staticserve.read_options(server["args"])
    assert args.errors == []
    assert str(args.root) == "/srv"
    assert args.port == server["ports"][0]["containerPort"]


def test_the_builders_flags_are_flags_its_commands_have() -> None:
    """Every flag the builder loop passes appears in --help of the command it is passed to.

    The loop runs nemik-exports and then nemik-serve --publish with the exports directory and the
    luthen withheld list, refusing a list older than 900 s (nemik:W636, W647).
    """
    command = " ".join(_containers()["builder"]["args"])
    exports_part, _, serve_part = command.partition("/app/.venv/bin/nemik-serve")
    exports_flags = {w for w in exports_part.split() if w.startswith("--")}
    serve_flags = {w for w in serve_part.split() if w.startswith("--")}
    assert exports_flags >= {"--root", "--withheld", "--out"}
    assert serve_flags >= {"--root", "--publish", "--exports", "--withheld"}
    assert "--withheld-max-age 900" in serve_part
    for tool, flags in (("nemik-exports", exports_flags), ("nemik-serve", serve_flags)):
        help_text = installed.run(tool, "--help").stdout
        assert [f for f in sorted(flags) if f not in help_text] == []


def test_one_publish_runs_at_a_time_in_the_pod() -> None:
    """The builder runs nemik-serve serially, as remove_partial_snaps relies on (nemik:W2064).

    A publish removes every snapshot dir that holds no source-key, which is only safe while no
    second build can be writing one. So the builder is one while loop that runs nemik-serve once
    per pass with no backgrounding, and no other container publishes. A later edit that adds a
    second publisher or backgrounds the build must replace that cleanup first.
    """
    containers = _containers()
    script = "\n".join(containers["builder"]["args"])
    assert script.count("nemik-serve") == 1
    assert script.count("while true") == 1
    assert "&&" in script
    assert "&" not in script.replace("&&", "").replace(">&2", "")
    assert "nohup" not in script
    assert "xargs" not in script
    assert _publishers(_pod()) == ["builder"]
    assert _writers(_pod()) == ["builder"]


SNAPSHOTS = "snapshots"


def _every_container(pod: PodSpec) -> list[Container]:
    """Every container the pod runs: its initContainers first, then its containers.

    Returns:
        The containers in pod order; a spec without initContainers contributes none.

    """
    return [*pod.get("initContainers", []), *pod["containers"]]


def _writers(pod: PodSpec) -> list[str]:
    """Name every container or initContainer that mounts the snapshots volume writable.

    This is the structural fact the one-publisher rule rests on (nemik:W2070): whatever a second
    publisher is called, however its command is wrapped, it can only write the snapshots if it
    mounts that volume without readOnly.

    Returns:
        The names, in pod order.

    """
    return [
        c["name"]
        for c in _every_container(pod)
        if any(
            m["name"] == SNAPSHOTS and not m.get("readOnly")
            for m in c.get("volumeMounts", [])
        )
    ]


def _publishers(pod: PodSpec) -> list[str]:
    """Name every container or initContainer whose command line runs nemik-serve --publish.

    Returns:
        The names, in pod order.

    """
    found = []
    for c in _every_container(pod):
        words = [*c.get("command", []), *c.get("args", [])]
        text = " ".join(words)
        if "nemik-serve" in text and "--publish" in text:
            found.append(c["name"])
    return found


def _pod_with(extra: Container, *, init: bool = False) -> PodSpec:
    """Build the real pod with one more container, as an initContainer or a sidecar.

    Returns:
        A copy of the pod spec carrying the extra container.

    """
    pod = _pod()
    if init:
        return {**pod, "initContainers": [*pod.get("initContainers", []), extra]}
    return {**pod, "containers": [*pod["containers"], extra]}


WRITABLE: list[Mount] = [{"name": SNAPSHOTS, "mountPath": "/srv"}]


def test_a_second_publisher_under_any_name_or_wrapper_is_seen() -> None:
    """nemik:W2070: a sidecar, an initContainer and a wrapped command each add a writer.

    MUTANT: the old check read the other containers' command text for --publish, so a sidecar
    that wrapped the publish in `sh -c "$CMD"`, or wrote /srv some other way, passed it.
    """
    named: Container = {"name": "publisher2", "volumeMounts": WRITABLE}
    wrapped: Container = {
        "name": "helper",
        "command": ["sh", "-c", "exec $PUBLISH"],
        "volumeMounts": WRITABLE,
    }
    literal: Container = {
        "name": "second",
        "command": ["/app/.venv/bin/nemik-serve", "--publish", "/srv"],
        "volumeMounts": [{"name": SNAPSHOTS, "mountPath": "/srv", "readOnly": True}],
    }
    assert _writers(_pod_with(named)) == ["builder", "publisher2"]
    assert _writers(_pod_with(wrapped)) == ["builder", "helper"]
    assert _writers(_pod_with(named, init=True)) == ["publisher2", "builder"]
    # a read-only mount that still runs the publish verb is caught by the other read
    assert _writers(_pod_with(literal)) == ["builder"]
    assert _publishers(_pod_with(literal)) == ["builder", "second"]


def test_a_reader_that_mounts_the_snapshots_read_only_is_not_a_writer() -> None:
    """The control: the real server mounts the volume read-only and counts for neither read."""
    pod = _pod()
    assert "server" not in _writers(pod)
    assert "server" not in _publishers(pod)


def test_a_sidecar_writing_another_volume_is_not_a_snapshots_writer() -> None:
    """The control for the volume name: a writable mount of some other volume is no publisher.

    MUTANT: a read that took any writable mount for a snapshots writer called every sidecar with a
    scratch directory a second publisher (it survived until this case was planted).
    """
    scratch: Container = {
        "name": "scratch",
        "volumeMounts": [{"name": "scratch", "mountPath": "/scratch"}],
    }
    assert _writers(_pod_with(scratch)) == ["builder"]


def test_the_snapshot_is_written_by_the_builder_and_only_read_by_the_server() -> None:
    """(d) The server mounts the snapshot read-only and never the export."""
    server, builder = _containers()["server"], _containers()["builder"]
    assert _mounts(server)["snapshots"]["readOnly"] is True
    assert not _mounts(builder)["snapshots"].get("readOnly")
    assert "export" not in _mounts(server), "the export is the builder's input only"
    assert _mounts(builder)["export"]["readOnly"] is True
    server_path = _mounts(server)["snapshots"]["mountPath"]
    assert server_path == _mounts(builder)["snapshots"]["mountPath"]


def test_the_builder_keeps_its_cache_on_a_claim_that_outlives_the_pod() -> None:
    """The cache serve saves under the publish directory is on luthen's claim, builder only."""
    text = DEPLOYMENT.read_text()
    server_part, builder_part = text.split("- name: builder")
    assert "{name: cache, mountPath: /srv/.cache}" in builder_part
    assert "name: cache" not in server_part, "the server only serves the snapshot"
    assert "persistentVolumeClaim: {claimName: nemik-cache}" in builder_part


def test_the_builder_knows_its_pod_so_its_gauges_read_apart() -> None:
    """Two builders sit behind one scrape target: the pod name reaches the gauges (W1074)."""
    builder_part = DEPLOYMENT.read_text().split("- name: builder")[1]
    assert "name: NEMIK_POD" in builder_part
    assert "fieldPath: metadata.name" in builder_part


def test_the_pods_a_rollout_can_run_fit_the_tenant_quota() -> None:
    """Replicas plus the declared surge pods, at their limits, stay under the tenant quota."""
    limits = sum(
        _mi(c["resources"]["limits"]["memory"]) for c in _containers().values()
    )
    spec = _spec()["spec"]
    pods = spec["replicas"] + spec["strategy"]["rollingUpdate"]["maxSurge"]
    assert limits * pods <= TENANT_QUOTA_MI, (
        f"{pods} pods x {limits:.0f} Mi > {TENANT_QUOTA_MI} Mi"
    )


def test_a_rollout_never_takes_every_replica_down() -> None:
    """The rollout is rolling with no surge pod and leaves at least one replica serving.

    nemik:W2159: the quota holds two pods at the larger builder limit, so there is no surge pod, and
    one replica keeps serving while the other restarts (the publish pauses for one restart).
    """
    spec = _spec()["spec"]
    rolling = spec["strategy"]["rollingUpdate"]
    assert spec["strategy"]["type"] == "RollingUpdate"
    assert rolling["maxSurge"] == 0
    assert rolling["maxUnavailable"] < spec["replicas"]


def test_every_container_keeps_the_restricted_security_context() -> None:
    """Restricted Pod Security: no escalation, read-only root, all capabilities dropped."""
    for name, container in _containers().items():
        context = container["securityContext"]
        assert context["allowPrivilegeEscalation"] is False, name
        assert context["readOnlyRootFilesystem"] is True, name
        assert context["capabilities"]["drop"] == ["ALL"], name
