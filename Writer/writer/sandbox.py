"""Run commands for the agent in a container on this computer.

The agent's commands, and the Lean code they build, run in a container (Docker, or
Podman where Docker isn't usable) with no network, no secrets, a read-only root file
system, all capabilities dropped, and only the project folder mounted (the CI scripts also
get a read-only copy of their input, in a volume of this writer's own). With gVisor
installed in Docker (Linux only), they also run under it. On macOS and Windows, Docker
runs every container inside a virtual machine, which adds another wall.

Podman runs rootless, in a user namespace, with the writer's own containers.conf
(podman-containers.conf) on top of the computer's, since a site's defaults can make
every container privileged, share the computer's namespaces or mount its folders. Before
the first command, check_isolation() runs a container and refuses to go on if it sees any
of that anyway. gVisor is used under Podman too when `runsc` is installed (on the PATH):
Podman runs it as its OCI runtime, and the same check confirms gVisor is really running.
What Podman can't give, such as gVisor when runsc isn't there or doesn't work rootless,
or, on cgroups v1, limits on CPU, memory and processes, tradeoffs() says, and the writer
shows it every time it starts. `[sandbox] gvisor` in writer.toml can turn gVisor off, or
require it, with either engine.

Downloading the toolchain and packages needs the network. That step only
ever sees `lean-toolchain`, `lakefile.toml` and `lake-manifest.json`, after
checking they name only allowed sources, never the project's Lean code.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

WRITER = Path(__file__).resolve().parent.parent

# The reviewer's dependency check, so the writer allows exactly what the reviewers allow.
_spec = importlib.util.spec_from_file_location("reviewer_sandbox", WRITER.parent / "Reviewer" / "app" / "sandbox.py")
reviewer_sandbox = importlib.util.module_from_spec(_spec)
sys.modules["reviewer_sandbox"] = reviewer_sandbox
_spec.loader.exec_module(reviewer_sandbox)
DEPENDENCY_FILES = reviewer_sandbox.DEPENDENCY_FILES
DependencyError = reviewer_sandbox.DependencyError
check_dependency_files = reviewer_sandbox.check_dependency_files
dependency_key = reviewer_sandbox.dependency_key

PREFIX = "physlib-writer"
ANSI_CODES = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

ENGINES = ("docker", "podman")
# The sandbox image's own user (Reviewer/sandbox/Dockerfile). Under Podman you are this user inside
# the container (--userns=keep-id), so what the sandbox writes in the project folder is yours.
RUNNER = "1000:1000"
# Laid over the computer's containers.conf whenever the writer runs Podman: no privileged containers,
# none of the computer's namespaces, mounts or devices. See check_isolation for what is then checked.
PODMAN_CONF = WRITER / "podman-containers.conf"
# What a sandboxed container may have mounted (from /proc/self/mountinfo): its own root, /proc, /dev,
# /sys and /tmp, the files the engine writes for it, and the writer's own mounts. Anything else came
# from the engine's configuration, such as a cluster's /project or /scratch, and the writer stops.
ENGINE_MOUNTS = ("/", "/etc/hosts", "/etc/hostname", "/etc/resolv.conf", "/etc/passwd", "/etc/group",
                 "/run/.containerenv", "/run/secrets", "/tmp")
ENGINE_MOUNT_TREES = ("/proc", "/dev", "/sys")
# Podman's own empty, in-memory folders for a --read-only container: allowed only as tmpfs.
ENGINE_TMPFS = ("/run", "/var/tmp")
# [sandbox] gvisor in writer.toml: "auto" uses gVisor when it is there and works, "off" never does,
# "required" stops the writer without it.
GVISOR_SETTINGS = ("auto", "off", "required")



def _read_inside(folder: Path, path: Path) -> str:
    """Read a regular file inside `folder`, refusing symlinks and paths that lead out of it."""
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(folder.resolve()):
        raise DependencyError(f"`{path.relative_to(folder)}` isn't a regular file inside the dependency folder.")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, encoding="utf-8") as handle:
        return handle.read()


@dataclass
class Result:
    code: int
    output: str

    @property
    def passed(self) -> bool:
        return self.code == 0


def engine_env(engine: str) -> dict[str, str] | None:
    """The environment to run the engine's command line in: for Podman, with the writer's containers.conf."""
    if engine != "podman":
        return None
    return {**os.environ, "CONTAINERS_CONF_OVERRIDE": str(PODMAN_CONF)}


def engine_cli(engine: str, *args: str) -> str:
    return subprocess.run([engine, *args], check=True, capture_output=True, text=True,
                          env=engine_env(engine)).stdout


def find_runsc() -> str | None:
    """gVisor's runsc for Podman to run containers with, from the PATH, as an absolute path."""
    found = shutil.which("runsc")
    return str(Path(found).resolve()) if found else None


def is_podman_in_disguise() -> bool:
    """Whether `docker` is Podman's Docker command line (podman-docker, or a cluster's module)."""
    try:
        version = subprocess.run(["docker", "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    return "podman" in (version.stdout + version.stderr).lower()


def engine_runs(engine: str) -> bool:
    if shutil.which(engine) is None:
        return False
    try:
        return subprocess.run([engine, "info"], capture_output=True, timeout=120,
                              env=engine_env(engine)).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def choose_engine(setting: str = "auto") -> tuple[str | None, str]:
    """The container engine to use, and why. PHYSLIB_SANDBOX_ENGINE, then `[sandbox] engine` in
    writer.toml, say which; "auto" (the default) takes Docker when it runs and is really Docker,
    else Podman when it runs. Writer/setup chooses the same way, so it builds the image there."""
    choice = os.environ.get("PHYSLIB_SANDBOX_ENGINE") or setting or "auto"
    if choice in ENGINES:
        return (choice, f"{choice}, as set") if engine_runs(choice) else (None, f"{choice} was set, but doesn't run")
    if choice != "auto":
        return None, f"unknown container engine {choice!r}: use auto, docker or podman"
    if engine_runs("docker"):
        if not is_podman_in_disguise():
            return "docker", "Docker"
        if engine_runs("podman"):
            return "podman", "Podman (`docker` here is Podman's Docker command line)"
    if engine_runs("podman"):
        return "podman", "Podman, since Docker isn't installed, isn't running, or this user can't use it"
    return None, "neither Docker nor Podman runs"


class Sandbox:
    def __init__(self, cfg: dict, deps_cfg: dict, workspace: Path, state: Path, engine: str = "docker"):
        self.cfg = cfg["sandbox"]
        self.engine = engine
        self.env = engine_env(engine)
        self.deps = deps_cfg
        self.workspace = workspace
        self.state = state
        # Created here: the first dependency download makes its temporary folder inside it.
        self.state.mkdir(parents=True, exist_ok=True)
        self.elan = f"{PREFIX}_elan"
        self.limits_enforced = True
        self.host: dict = {}
        self.gvisor = self.cfg.get("gvisor", "auto")
        if self.gvisor not in GVISOR_SETTINGS:
            raise SystemExit(f"Unknown [sandbox] gvisor setting {self.gvisor!r}: use auto, off or required.")
        # Why gVisor isn't used though it was found (it couldn't run a container), for tradeoffs().
        self.gvisor_failure: str | None = None
        # The engine's command line, with its global options: for Podman, the OCI runtime.
        self.cli = [engine]
        if engine == "podman":
            # You, mapped to the image's user; files the sandbox makes are yours, on this computer.
            self.identity = ["--userns", f"keep-id:uid={RUNNER.split(':')[0]},gid={RUNNER.split(':')[1]}",
                             "--user", RUNNER]
            # Also given on the command line, in case a later containers.conf than the writer's sets them.
            self.hardening = ["--privileged=false", "--pid", "private", "--ipc", "private", "--uts", "private",
                              "--cgroupns", "private"]
            self.host = json.loads(engine_cli(engine, "info", "--format", "json")).get("host", {})
            # Rootless Podman on cgroups v1 can't limit CPU, memory or processes: it ignores the options,
            # with a warning in every command's output. Not given then; tradeoffs() says so instead.
            self.limits_enforced = not (self.host.get("security", {}).get("rootless")
                                        and self.host.get("cgroupVersion") == "v1")
            # gVisor when runsc is installed: Podman takes it as its OCI runtime, by path, as a global
            # option. check_isolation confirms it runs, and goes on without it (auto) if it can't.
            self.runtime = find_runsc() if self.gvisor != "off" else None
            self._use_runtime()
        else:
            self.identity = ["--user", f"{os.getuid()}:{os.getgid()}"]
            self.hardening = []
            # gVisor when Docker has it (Linux), on KVM when that is registered too (as the reviewer server does).
            runtimes = engine_cli(engine, "info", "--format", "{{json .Runtimes}}")
            self.runtime = None if self.gvisor == "off" else next(
                (name for name in ("runsc-kvm", "runsc") if f'"{name}"' in runtimes), None)
            if self.runtime is None and self.gvisor == "required":
                raise SystemExit("gVisor is required ([sandbox] gvisor in writer.toml), but Docker has no runsc "
                                 "runtime. Install it (https://gvisor.dev/docs/user_guide/install/), or set "
                                 "gvisor = \"auto\".")
        self.deps_volume: str | None = None
        # What the CI scripts read (/ci-input), in a volume of this writer's own rather than shared from
        # this computer's folder: Docker Desktop's file sharing can show a container a file as it was a
        # moment before, missing, when it was just deleted and made again (see fill_ci_input).
        self.ci_volume = f"{PREFIX}_ci-input-{hashlib.sha256(str(state.resolve()).encode()).hexdigest()[:12]}"

    def _use_runtime(self) -> None:
        """Podman's command line for self.runtime: runsc rootless, and without cgroups where rootless
        Podman can't have them (cgroups v1), as runsc would otherwise fail to set them up."""
        self.cli = ["podman"]
        if self.runtime:
            self.cli += ["--runtime", self.runtime]
            if not self.limits_enforced:
                self.cli += ["--runtime-flag", "ignore-cgroups"]

    # ------------------------------------------------------------ what this sandbox is

    def tradeoffs(self) -> list[str]:
        """What this sandbox gives up against the reviewers' (Docker with gVisor and limits), to show."""
        found = []
        if self.engine == "podman":
            if self.runtime:
                found.append("The sandbox runs in Podman, rootless, under gVisor (runsc): a second wall, as "
                             "on the reviewers, but gVisor rootless under Podman is less tried than under "
                             "Docker.")
            else:
                why = (f" runsc is installed, but couldn't run the sandbox: {self.gvisor_failure}"
                       if self.gvisor_failure else
                       " Installing runsc on the PATH adds it: https://gvisor.dev/docs/user_guide/install/"
                       if self.gvisor != "off" else " (gvisor = \"off\" in writer.toml)")
                found.append("The sandbox runs in Podman, rootless: in a user namespace with seccomp and no "
                             "capabilities, but without gVisor, so the code it builds runs on this computer's "
                             f"kernel. A kernel bug could let it out.{why}")
            if not self.limits_enforced:
                job = os.environ.get("SLURM_JOB_ID")
                found.append(
                    "Limits on CPU, memory and processes are NOT enforced: rootless Podman on cgroups v1 "
                    f"can't set them, so `cpus`, `memory` and `pids` in writer.toml are ignored. A runaway "
                    f"build can use all of this computer's memory and CPU, and fork without limit"
                    + (f". This runs in Slurm job {job}, whose own limits still apply." if job else
                       ". Run the writer inside a job with its own limits, such as a Slurm allocation, "
                       "not on a shared login node."))
        elif not self.runtime:
            found.append("gVisor isn't available, so commands run in an ordinary Docker container.")
        return found

    def check_isolation(self) -> None:
        """Run one container as every command runs, and stop if the engine gave it more than the writer
        asked for: any capability, privileges it could gain, no seccomp filter, another process of this
        computer, a network, or a mount of a folder of this computer; or, with runsc, no gVisor. Podman
        reads containers.conf files the writer doesn't control, so this is checked rather than trusted.

        If runsc can't start the container at all, the writer goes on without gVisor (gvisor = "auto",
        and tradeoffs() says why) or stops (gvisor = "required"). Once a container runs, any problem stops
        the writer."""
        if self.engine != "podman":
            return
        if self.gvisor == "required" and not self.runtime:
            raise SystemExit("gVisor is required ([sandbox] gvisor in writer.toml), but runsc isn't on the PATH. "
                             "Install it (https://gvisor.dev/docs/user_guide/install/), or set gvisor = \"auto\".")
        result = self._run(["sh", "-c", ISOLATION_PROBE], mounts=[], network="none", workdir="/tmp",
                           timeout_minutes=2)
        if not result.passed and self.runtime:
            failure = " ".join(result.output.split())[-500:] or f"exit code {result.code}"
            if self.gvisor == "required":
                raise SystemExit(f"gVisor is required ([sandbox] gvisor in writer.toml), but runsc couldn't run "
                                 f"the sandbox under Podman: {failure}")
            self.gvisor_failure, self.runtime = failure, None
            self._use_runtime()
            result = self._run(["sh", "-c", ISOLATION_PROBE], mounts=[], network="none", workdir="/tmp",
                               timeout_minutes=2)
        problems = (isolation_problems(result.output, gvisor=bool(self.runtime)) if result.passed
                    else [f"the check failed: {result.output}"])
        if problems:
            raise SystemExit(
                "Podman doesn't isolate the sandbox as the writer needs, so nothing was run:\n  - "
                + "\n  - ".join(problems)
                + f"\nThe writer lays {PODMAN_CONF} over Podman's configuration; something configured later, "
                  "such as CONTAINERS_CONF or a containers.conf.d folder, may undo it. Use Docker, or fix that.")

    # ------------------------------------------------------------ running commands

    def _run(self, command: list[str], *, mounts: list[str], network: str, workdir: str,
             timeout_minutes: int) -> Result:
        name = f"{PREFIX}-{uuid.uuid4().hex[:12]}"
        args = [*self.cli, "run", "--rm", "--name", name, *self.identity, *self.hardening,
                "--read-only", "--tmpfs", "/tmp:size=2g,exec", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges:true"]
        if self.limits_enforced:
            args += ["--cpus", str(self.cfg["cpus"]), "--memory", self.cfg["memory"],
                     "--pids-limit", str(self.cfg["pids"])]
        # Unpacking Mathlib's and Physlib's caches opens thousands of files at once.
        args += ["--ulimit", "nofile=65536:65536",
                "--network", network, "-e", "HOME=/tmp", "-e", "ELAN_HOME=/elan",
                "-e", "MATHLIB_NO_CACHE_ON_UPDATE=1", "-w", workdir]
        if self.runtime and self.engine == "docker":   # Podman's is in self.cli, a global option
            args += ["--runtime", self.runtime]
        for mount in mounts:
            args += ["--mount", self._mount(mount)]
        args += [self.cfg["image"], "timeout", f"{timeout_minutes}m", *command]
        try:
            proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  timeout=timeout_minutes * 60 + 120, env=self.env)
            code, output = proc.returncode, proc.stdout
        except subprocess.TimeoutExpired as error:
            subprocess.run([*self.cli, "rm", "-f", name], capture_output=True, env=self.env)
            code, output = 124, error.stdout or b""
        return Result(code, ANSI_CODES.sub("", output.decode(errors="replace")))

    def _mount(self, mount: str) -> str:
        """A --mount for this engine. Podman has no volume-nocopy option; it doesn't need one, as under
        keep-id a new volume is already yours, as the image's user, wherever it is mounted."""
        if self.engine == "podman":
            return ",".join(part for part in mount.split(",") if part != "volume-nocopy")
        return mount

    def _work_mounts(self, ci_input: Path | None = None) -> list[str]:
        # The packages are mounted at /work/.lake/packages. If that folder didn't exist in the
        # workspace, Docker on Linux would create it, and .lake with it, owned by root, and Lean
        # couldn't write /work/.lake/config. Made here first, they are yours.
        (self.workspace / ".lake" / "packages").mkdir(parents=True, exist_ok=True)
        mounts = [f"type=bind,src={self.workspace},dst=/work",
                  f"type=volume,src={self.deps_volume},dst=/work/.lake/packages,volume-nocopy",
                  f"type=volume,src={self.elan},dst=/elan,readonly,volume-nocopy"]
        if ci_input:
            mounts += [f"type=volume,src={self.ci_volume},dst=/ci-input,readonly,volume-nocopy",
                       f"type=bind,src={WRITER.parent / 'Reviewer' / 'CI-scripts'},dst=/ci-scripts,readonly"]
        return mounts

    def fill_ci_input(self, ci_input: Path) -> None:
        """Make this writer's /ci-input volume hold exactly `ci_input` (source/, changed-files.txt, task.txt),
        streamed in as a tar through a short-lived container with no network. The CI containers then
        mount the volume, as the reviewer's do, so what they read never goes through Docker Desktop's
        sharing of this computer's folders. Links are copied as links, never followed.

        The volume is made afresh each time and given to you, and the files are unpacked as you: the
        writer's umask (077) makes them readable only by their owner, and the CI scripts run as you."""
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as tar:
            for child in sorted(ci_input.iterdir()):
                tar.add(child, arcname=child.name, recursive=True)
        # Also clears files an older writer unpacked as root.
        engine_cli(self.engine, "volume", "rm", "-f", self.ci_volume)
        self._volume_for_user(self.ci_volume)
        subprocess.run([*self.cli, "run", "--rm", "-i", *self.identity, *self.hardening, "--network", "none",
                        "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                        "--mount", f"type=volume,src={self.ci_volume},dst=/ci-input", self.cfg["image"],
                        "sh", "-c", "cd /ci-input && tar -x -f -"],
                       input=archive.getvalue(), capture_output=True, check=True, timeout=300, env=self.env)

    def _ensure_dependencies(self) -> Result | None:
        """Download the dependencies again if the agent changed them. Returns an error, if any."""
        try:
            self.prepare_dependencies()
        except (DependencyError, RuntimeError) as error:
            return Result(1, f"The dependencies aren't ready: {error}")
        return None

    def run(self, command: str) -> Result:
        """Run a shell command in /work, the project, with no network."""
        if error := self._ensure_dependencies():
            return error
        return self._run(["sh", "-c", command], mounts=self._work_mounts(), network="none",
                         workdir="/work", timeout_minutes=self.cfg["command_timeout_minutes"])

    def run_ci(self, build_command: list[str], ci_input: Path) -> list[tuple[str, Result]]:
        """Every CI script the reviewers run, as the reviewers run them: those whose names start with `0`
        (the static security checks) first, then, if they pass, the build, then the others."""
        if error := self._ensure_dependencies():
            return [("dependencies", error)]
        try:
            self.fill_ci_input(ci_input)
        except (subprocess.SubprocessError, OSError) as error:
            detail = getattr(error, "stderr", b"") or b""
            return [("ci-input", Result(1, f"Couldn't prepare the CI scripts' input in {self.engine}: {error} "
                                           f"{detail.decode(errors='replace').strip()[-2000:]}"))]
        folder = WRITER.parent / "Reviewer" / "CI-scripts"
        scripts = sorted(p.name for p in folder.iterdir() if p.is_file() and os.access(p, os.X_OK))

        def script(name: str) -> tuple[str, Result]:
            return name, self._run([f"/ci-scripts/{name}"], mounts=self._work_mounts(ci_input), network="none",
                                   workdir="/work", timeout_minutes=self.cfg["command_timeout_minutes"])
        # Before the build: they read the change as text, and nothing of it is built unless they pass.
        results = [script(name) for name in scripts if name.startswith("0")]
        if not all(result.passed for _, result in results):
            return results
        results.append(("build", self._run(build_command, mounts=self._work_mounts(), network="none",
                                           workdir="/work", timeout_minutes=self.cfg["command_timeout_minutes"])))
        if not results[-1][1].passed:
            return results
        results += [script(name) for name in scripts if not name.startswith("0")]
        return results

    # ------------------------------------------------------------ dependencies

    def _volume_for_user(self, volume: str) -> None:
        if self.engine == "podman":
            # A volume Podman makes is owned by you, who are the image's user inside (keep-id), so it is
            # writable as it is; a container as root to chown it would be a needless privileged run.
            if subprocess.run(["podman", "volume", "exists", volume], capture_output=True, env=self.env).returncode:
                engine_cli(self.engine, "volume", "create", volume)
            return
        engine_cli(self.engine, "volume", "create", volume)
        engine_cli(self.engine, "run", "--rm", "--user", "0", "--network", "none", "--mount",
                   f"type=volume,src={volume},dst=/v", self.cfg["image"], "chown", self.identity[1], "/v")

    def _dependency_files(self) -> dict[str, str]:
        files = {}
        for name in DEPENDENCY_FILES:
            path = self.workspace / name
            if path.is_symlink() or not path.is_file():
                raise DependencyError(f"`{name}` is missing, or isn't a regular file.")
            files[name] = path.read_text()
        if (self.workspace / "lakefile.lean").exists():
            raise DependencyError("`lakefile.lean` isn't allowed: use `lakefile.toml`, which can't run code.")
        check_dependency_files(files, self.deps)
        return files

    def _with_dependency_files(self, files: dict[str, str], command: list[str], volume: str | None,
                               timeout_minutes: int) -> tuple[Result, dict[str, str]]:
        """Run a command with network access in a folder holding only the three dependency files."""
        with tempfile.TemporaryDirectory(prefix="deps-", dir=self.state) as tmp:
            folder = Path(tmp)
            for name, content in files.items():
                (folder / name).write_text(content)
            (folder / ".lake" / "packages").mkdir(parents=True)
            # volume-nocopy: an empty volume mounted where the image has a folder (such as /elan) would
            # otherwise take that folder's owner (the image's user, 1000), undoing _volume_for_user.
            mounts = [f"type=bind,src={folder},dst=/prep", f"type=volume,src={self.elan},dst=/elan,volume-nocopy"]
            if volume:
                mounts.append(f"type=volume,src={volume},dst=/prep/.lake/packages,volume-nocopy")
            result = self._run(command, mounts=mounts, network="bridge", workdir="/prep",
                               timeout_minutes=timeout_minutes)
            # The container had network access and wrote into this folder, so
            # read its files without following links (a link could point at
            # your secrets).
            after = {name: _read_inside(folder, folder / name) for name in DEPENDENCY_FILES}
            # The toolchain each package asks for, so a bump can match Physlib's.
            for toolchain in sorted((folder / ".lake" / "packages").glob("*/lean-toolchain")):
                after[f"toolchain of {toolchain.parent.name}"] = _read_inside(folder, toolchain).strip()
        return result, after

    def prepare_dependencies(self, log=print) -> None:
        """Download the toolchain and packages for the workspace's dependency files, once per version."""
        files = self._dependency_files()
        volume = f"{PREFIX}-deps-{dependency_key(files, self.deps['command'])}"
        self._volume_for_user(self.elan)
        ready = self.state / f"{volume}.ready"
        if not ready.exists():
            log("Downloading Lean, the dependencies, and Mathlib's and Physlib's prebuilt files. This happens "
                "once for each version and takes several minutes, without output until it's done.")
            subprocess.run([self.engine, "volume", "rm", "-f", volume], capture_output=True, env=self.env)
            self._volume_for_user(volume)
            result, _ = self._with_dependency_files(files, self.deps["command"], volume,
                                                    self.deps["timeout_minutes"])
            if not result.passed:
                raise RuntimeError(f"Downloading the dependencies failed:\n{result.output[-5000:]}")
            ready.parent.mkdir(parents=True, exist_ok=True)
            ready.touch()
        self.deps_volume = volume

    def update_dependencies(self, package: str) -> Result:
        """Run `lake update` on the dependency files, with network, and copy the new manifest back.

        Only the manifest comes back, and only if it names allowed sources.
        """
        files = self._dependency_files()
        command = ["lake", "update"] + ([package] if package else [])
        result, after = self._with_dependency_files(files, command, None, self.deps["timeout_minutes"])
        if not result.passed:
            return result
        try:
            check_dependency_files({**files, "lake-manifest.json": after["lake-manifest.json"]}, self.deps)
        except DependencyError as error:
            return Result(1, f"{result.output}\nThe updated manifest was refused: {error}")
        (self.workspace / "lake-manifest.json").write_text(after["lake-manifest.json"])
        toolchains = "\n".join(f"{key}: {value}" for key, value in after.items() if key.startswith("toolchain of"))
        return Result(0, f"{result.output}\nUpdated lake-manifest.json.\n"
                         f"Toolchains the packages ask for:\n{toolchains or 'none found'}")


ISOLATION_PROBE = (
    "grep -E '^(CapEff|CapPrm|NoNewPrivs|Seccomp):' /proc/self/status; echo ==; "
    # Each mount point and its file system type, after the "-" that ends the optional fields.
    "awk '{for (i = 7; i <= NF; i++) if ($i == \"-\") {print $5, $(i + 1); break}}' /proc/self/mountinfo; "
    "echo ==; ls /proc; echo ==; tail -n +3 /proc/net/dev | cut -d: -f1; echo ==; "
    # gVisor's kernel log starts "Starting gVisor..."; outside it, reading the host's is refused.
    "dmesg 2>/dev/null | head -n 3")


def isolation_problems(output: str, gvisor: bool = False) -> list[str]:
    """What check_isolation's probe saw that a sandbox must not have, in plain words. Under gVisor, its
    own kernel answers the probe and filters every system call itself: a field of /proc/self/status it
    leaves out isn't counted against it, and its own seccomp filter isn't asked for; but gVisor must be
    seen running."""
    parts = output.split("==\n")
    if len(parts) != 5:
        return [f"its output couldn't be read: {output[-500:]}"]
    status, mounts, processes, interfaces, kernel = parts
    found = []
    if gvisor and "gvisor" not in kernel.lower():
        found.append("runsc was asked for, but the container doesn't run under gVisor")
    fields = {key.strip(): value.strip() for key, _, value in
              (line.partition(":") for line in status.splitlines() if ":" in line)}
    for name in ("CapEff", "CapPrm"):
        value = fields.get(name, "" if gvisor else "?")
        if value and (not re.fullmatch(r"[0-9a-fA-F]+", value) or int(value, 16) != 0):
            found.append(f"it has capabilities ({name} {value}): it runs privileged")
    if fields.get("NoNewPrivs", "" if gvisor else "?") not in ("1", ""):
        found.append("it could gain privileges (no-new-privileges isn't set)")
    if not gvisor and fields.get("Seccomp") != "2":
        found.append("it runs without a seccomp filter on its system calls")
    others = []
    for line in mounts.splitlines():
        point, _, kind = line.strip().partition(" ")
        if not point or point in ENGINE_MOUNTS or (point in ENGINE_TMPFS and kind == "tmpfs") \
                or any(point == tree or point.startswith(tree + "/") for tree in ENGINE_MOUNT_TREES):
            continue
        others.append(point)
    if others:
        found.append(f"it has folders of this computer mounted: {', '.join(sorted(set(others)))}")
    pids = [entry for entry in processes.split() if entry.isdigit()]
    if len(pids) > 5:
        found.append(f"it sees {len(pids)} processes: it shares this computer's process namespace")
    networks = [name.strip() for name in interfaces.split() if name.strip() and name.strip() != "lo"]
    if networks:
        found.append(f"it has network interfaces with --network none ({', '.join(networks)}): "
                     "it shares this computer's network")
    return found


def check_engine(cfg: dict) -> str:
    """The container engine for the sandbox (see choose_engine), ready with the sandbox image; else stop."""
    engine, why = choose_engine(cfg["sandbox"].get("engine", "auto"))
    if engine is None:
        raise SystemExit(f"No container engine for the sandbox: {why}. Install and start Docker (Docker Desktop "
                         "on macOS and Windows), or Podman, then run ./Writer/setup.")
    image = cfg["sandbox"]["image"]
    if subprocess.run([engine, "image", "inspect", image], capture_output=True, env=engine_env(engine)).returncode:
        raise SystemExit(f"The sandbox image {image} isn't built in {engine}. Run ./Writer/setup "
                         "(physlib-frontier setup) to build it.")
    return engine
