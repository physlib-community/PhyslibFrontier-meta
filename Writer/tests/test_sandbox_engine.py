"""The sandbox's container engine (writer/sandbox.py): Docker when it runs, else Podman, and what Podman is
given and checked so it isolates as Docker does. No engine runs here: its command line is replaced.

Run from Writer/: python3 -m unittest discover -s tests
"""

import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

WRITER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WRITER / "writer"))
import sandbox  # noqa: E402

CFG = tomllib.loads((WRITER / "writer.toml").read_text())

# What check_isolation's probe prints in a container isolated as it should be (rootless Podman, with
# the writer's containers.conf), and in one run with an HPC cluster's defaults (privileged, the
# computer's namespaces, its /project and /scratch mounted).
ISOLATED = ("CapPrm:\t0000000000000000\nCapEff:\t0000000000000000\nNoNewPrivs:\t1\nSeccomp:\t2\n==\n"
            "/ fuse.fuse-overlayfs\n/tmp tmpfs\n/run tmpfs\n/proc proc\n/dev tmpfs\n/sys sysfs\n/var/tmp tmpfs\n"
            "/dev/pts devpts\n/dev/mqueue mqueue\n/sys/fs/cgroup tmpfs\n/etc/hosts xfs\n/etc/hostname xfs\n"
            "/run/.containerenv tmpfs\n/proc/acpi tmpfs\n/dev/null devtmpfs\n/dev/shm tmpfs\n"
            "==\n1\n7\nacpi\nself\n==\n    lo\n==\n")
# The same container under gVisor: its kernel answers, with its own log and no seccomp filter of its own
# (it filters every call itself); it may leave fields of /proc/self/status out.
UNDER_GVISOR = (ISOLATED.replace("NoNewPrivs:\t1\nSeccomp:\t2\n", "Seccomp:\t0\n")
                + "[   0.000000] Starting gVisor...\n[   0.1] Reticulating splines...\n")
SITE_DEFAULTS = ("CapPrm:\t000001ffffffffff\nCapEff:\t000001ffffffffff\nNoNewPrivs:\t0\nSeccomp:\t0\n==\n"
                 "/ overlay\n/proc proc\n/sys sysfs\n/tmp tmpfs\n/project lustre\n/scratch xfs\n/global nfs\n"
                 "/var/tmp xfs\n/etc/hosts xfs\n"
                 "==\n" + "\n".join(str(n) for n in range(1, 1300)) + "\nself\n==\n    lo\n  eth0\n   ib0\n==\n")


def engines(runs: set[str], disguised: bool = False):
    return (mock.patch.object(sandbox, "engine_runs", side_effect=lambda name: name in runs),
            mock.patch.object(sandbox, "is_podman_in_disguise", return_value=disguised))


def choose(runs: set[str], setting: str = "auto", disguised: bool = False, env: str | None = None):
    first, second = engines(runs, disguised)
    environ = {k: v for k, v in os.environ.items() if k != "PHYSLIB_SANDBOX_ENGINE"}
    if env:
        environ["PHYSLIB_SANDBOX_ENGINE"] = env
    with first, second, mock.patch.dict(os.environ, environ, clear=True):
        return sandbox.choose_engine(setting)[0]


class ChoosingTheEngine(unittest.TestCase):
    def test_docker_when_it_runs(self):
        self.assertEqual(choose({"docker", "podman"}), "docker")

    def test_podman_when_docker_does_not_run(self):
        self.assertEqual(choose({"podman"}), "podman")

    def test_docker_that_is_podman_counts_as_podman(self):
        self.assertEqual(choose({"docker", "podman"}, disguised=True), "podman")

    def test_neither(self):
        self.assertIsNone(choose(set()))

    def test_a_setting_is_followed(self):
        self.assertEqual(choose({"docker", "podman"}, setting="podman"), "podman")
        self.assertIsNone(choose({"podman"}, setting="docker"))

    def test_the_environment_comes_before_the_setting(self):
        self.assertEqual(choose({"docker", "podman"}, setting="docker", env="podman"), "podman")

    def test_an_unknown_engine_is_refused(self):
        self.assertIsNone(choose({"docker"}, setting="lxc"))

    def test_writer_toml_says_auto(self):
        self.assertEqual(CFG["sandbox"]["engine"], "auto")


def podman_info(cgroups: str = "v1", rootless: bool = True) -> str:
    return json.dumps({"host": {"cgroupVersion": cgroups, "security": {"rootless": rootless}}})


def box_for(engine: str, info: str, runsc: str | None = None, gvisor: str = "auto"):
    folder = tempfile.TemporaryDirectory()
    cfg = {**CFG, "sandbox": {**CFG["sandbox"], "gvisor": gvisor}}
    with mock.patch.object(sandbox, "engine_cli", return_value=info), \
            mock.patch.object(sandbox, "find_runsc", return_value=runsc):
        box = sandbox.Sandbox(cfg, {}, Path(folder.name), Path(folder.name) / "state", engine=engine)
    return box, folder


def run_args(box) -> tuple[list[str], dict | None]:
    seen = {}

    def fake(args, **kwargs):
        seen["args"], seen["env"] = args, kwargs.get("env")
        return subprocess.CompletedProcess(args, 0, stdout=b"")
    with mock.patch.object(sandbox.subprocess, "run", side_effect=fake):
        box._run(["true"], mounts=["type=volume,src=v,dst=/elan,readonly,volume-nocopy"], network="none",
                 workdir="/work", timeout_minutes=1)
    return seen["args"], seen["env"]


class PodmanSandbox(unittest.TestCase):
    def setUp(self):
        self.box, folder = box_for("podman", podman_info("v1"))
        self.addCleanup(folder.cleanup)
        self.args, self.env = run_args(self.box)

    def test_runs_as_you_mapped_to_the_images_user(self):
        self.assertIn("keep-id:uid=1000,gid=1000", self.args)
        self.assertEqual(self.args[self.args.index("--user") + 1], "1000:1000")

    def test_never_privileged_and_never_the_computers_namespaces(self):
        self.assertIn("--privileged=false", self.args)
        for namespace in ("--pid", "--ipc", "--uts", "--cgroupns"):
            self.assertEqual(self.args[self.args.index(namespace) + 1], "private")
        self.assertIn("ALL", self.args)
        self.assertIn("no-new-privileges:true", self.args)

    def test_always_with_the_writers_containers_conf(self):
        self.assertEqual(self.env["CONTAINERS_CONF_OVERRIDE"], str(sandbox.PODMAN_CONF))

    def test_the_writers_containers_conf_undoes_a_sites_defaults(self):
        conf = tomllib.loads(sandbox.PODMAN_CONF.read_text())["containers"]
        self.assertIs(conf["privileged"], False)
        self.assertEqual((conf["mounts"], conf["devices"], conf["volumes"]), ([], [], []))
        for namespace in ("pidns", "ipcns", "utsns", "cgroupns", "netns"):
            self.assertEqual(conf[namespace], "private")

    def test_volume_nocopy_is_left_out(self):
        mount = self.args[self.args.index("--mount") + 1]
        self.assertEqual(mount, "type=volume,src=v,dst=/elan,readonly")

    def test_no_gvisor(self):
        self.assertIsNone(self.box.runtime)
        self.assertIn("without gVisor", " ".join(self.box.tradeoffs()))

    def test_on_cgroups_v1_limits_are_not_given_and_that_is_said(self):
        self.assertNotIn("--cpus", self.args)
        self.assertNotIn("--memory", self.args)
        self.assertNotIn("--pids-limit", self.args)
        self.assertIn("NOT enforced", " ".join(self.box.tradeoffs()))

    def test_on_cgroups_v2_limits_are_given(self):
        box, folder = box_for("podman", podman_info("v2"))
        self.addCleanup(folder.cleanup)
        args, _ = run_args(box)
        self.assertIn("--cpus", args)
        self.assertIn("--pids-limit", args)
        self.assertNotIn("NOT enforced", " ".join(box.tradeoffs()))


RUNSC = "/opt/gvisor/runsc"


class PodmanWithGvisor(unittest.TestCase):
    def box(self, cgroups: str = "v1", gvisor: str = "auto"):
        box, folder = box_for("podman", podman_info(cgroups), runsc=RUNSC, gvisor=gvisor)
        self.addCleanup(folder.cleanup)
        return box

    def test_runsc_is_podmans_runtime_a_global_option(self):
        args, _ = run_args(self.box())
        self.assertEqual(args[:5], ["podman", "--runtime", RUNSC, "--runtime-flag", "ignore-cgroups"])
        self.assertEqual(args.count("--runtime"), 1)
        self.assertIn("keep-id:uid=1000,gid=1000", args)

    def test_with_cgroups_v2_runsc_keeps_them(self):
        args, _ = run_args(self.box("v2"))
        self.assertEqual(args[:4], ["podman", "--runtime", RUNSC, "run"])
        self.assertIn("--cpus", args)

    def test_said_and_checked(self):
        box = self.box()
        with mock.patch.object(box, "_run", return_value=sandbox.Result(0, UNDER_GVISOR)):
            box.check_isolation()
        self.assertEqual(box.runtime, RUNSC)
        self.assertIn("under gVisor", " ".join(box.tradeoffs()))
        self.assertNotIn("without gVisor", " ".join(box.tradeoffs()))

    def test_runsc_asked_for_but_not_running_stops_the_writer(self):
        box = self.box()
        with mock.patch.object(box, "_run", return_value=sandbox.Result(0, ISOLATED)):
            with self.assertRaises(SystemExit) as stopped:
                box.check_isolation()
        self.assertIn("doesn't run under gVisor", str(stopped.exception))

    def test_if_runsc_cant_start_the_writer_goes_on_without_it_and_says_why(self):
        box = self.box()
        results = [sandbox.Result(125, "runsc: rootless: operation not permitted"), sandbox.Result(0, ISOLATED)]
        with mock.patch.object(box, "_run", side_effect=results) as run:
            box.check_isolation()
        self.assertEqual(run.call_count, 2)
        self.assertIsNone(box.runtime)
        self.assertEqual(box.cli, ["podman"])
        said = " ".join(box.tradeoffs())
        self.assertIn("without gVisor", said)
        self.assertIn("operation not permitted", said)

    def test_required_and_cant_start_stops(self):
        box = self.box(gvisor="required")
        with mock.patch.object(box, "_run", return_value=sandbox.Result(125, "runsc: no")):
            with self.assertRaises(SystemExit) as stopped:
                box.check_isolation()
        self.assertIn("required", str(stopped.exception))

    def test_required_and_absent_stops_before_any_container(self):
        box, folder = box_for("podman", podman_info(), runsc=None, gvisor="required")
        self.addCleanup(folder.cleanup)
        with mock.patch.object(box, "_run") as run, self.assertRaises(SystemExit):
            box.check_isolation()
        run.assert_not_called()

    def test_off_never_uses_it(self):
        box = self.box(gvisor="off")
        self.assertIsNone(box.runtime)
        self.assertEqual(box.cli, ["podman"])
        self.assertIn("off", " ".join(box.tradeoffs()))

    def test_an_unknown_setting_is_refused(self):
        with self.assertRaises(SystemExit):
            self.box(gvisor="maybe")

    def test_writer_toml_says_auto(self):
        self.assertEqual(CFG["sandbox"]["gvisor"], "auto")


class DockerSandbox(unittest.TestCase):
    def test_as_before(self):
        box, folder = box_for("docker", '{"runc":{}}')
        self.addCleanup(folder.cleanup)
        args, env = run_args(box)
        self.assertEqual(args[0], "docker")
        self.assertEqual(args[args.index("--user") + 1], f"{os.getuid()}:{os.getgid()}")
        self.assertIn("--cpus", args)
        self.assertNotIn("--privileged=false", args)
        self.assertIn("type=volume,src=v,dst=/elan,readonly,volume-nocopy", args)
        self.assertIsNone(env)

    def test_gvisor_off_and_required(self):
        box, folder = box_for("docker", '{"runc":{},"runsc":{}}', gvisor="off")
        self.addCleanup(folder.cleanup)
        self.assertIsNone(box.runtime)
        with self.assertRaises(SystemExit):
            box_for("docker", '{"runc":{}}', gvisor="required")
        box, folder = box_for("docker", '{"runc":{},"runsc":{}}', gvisor="required")
        self.addCleanup(folder.cleanup)
        self.assertEqual(box.runtime, "runsc")


class Isolation(unittest.TestCase):
    def test_an_isolated_container_passes(self):
        self.assertEqual(sandbox.isolation_problems(ISOLATED), [])

    def test_a_sites_defaults_are_each_named(self):
        problems = " ".join(sandbox.isolation_problems(SITE_DEFAULTS))
        for expected in ("privileged", "gain privileges", "seccomp", "/project", "/scratch", "/var/tmp", "processes",
                         "eth0"):
            self.assertIn(expected, problems)

    def test_under_gvisor_its_own_kernel_answers(self):
        self.assertEqual(sandbox.isolation_problems(UNDER_GVISOR, gvisor=True), [])
        # Without gVisor, the same answers aren't enough.
        self.assertTrue(sandbox.isolation_problems(UNDER_GVISOR))

    def test_under_gvisor_capabilities_still_count(self):
        privileged = UNDER_GVISOR.replace("CapEff:\t0000000000000000", "CapEff:\t000001ffffffffff")
        self.assertIn("privileged", " ".join(sandbox.isolation_problems(privileged, gvisor=True)))

    def test_unreadable_output_fails(self):
        self.assertTrue(sandbox.isolation_problems("something else"))

    def test_the_writer_stops_when_isolation_fails(self):
        box, folder = box_for("podman", podman_info())
        self.addCleanup(folder.cleanup)
        with mock.patch.object(box, "_run", return_value=sandbox.Result(0, SITE_DEFAULTS)):
            with self.assertRaises(SystemExit) as stopped:
                box.check_isolation()
        self.assertIn("/project", str(stopped.exception))

    def test_docker_is_not_probed(self):
        box, folder = box_for("docker", "{}")
        self.addCleanup(folder.cleanup)
        with mock.patch.object(box, "_run") as run:
            box.check_isolation()
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
