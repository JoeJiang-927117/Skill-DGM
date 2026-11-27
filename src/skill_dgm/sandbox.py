"""Run Skill code with a local Linux Docker daemon and explicit filesystem mounts."""

from __future__ import annotations

import os
import selectors
import stat
import subprocess
import time
import uuid
from contextvars import ContextVar
from pathlib import Path

IMAGE = "python:3.12-slim"
runner_network: ContextVar[str] = ContextVar("runner_network", default="none")


class SandboxError(RuntimeError):
    """Sandbox infrastructure or output validation failed."""


def check_workspace(directory: Path) -> None:
    # Host-side inspectors must never follow links or open pipes from a guest.
    for path in directory.rglob("*"):
        mode = path.lstat().st_mode
        if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
            raise SandboxError(
                f"Unsupported workspace entry: {path.relative_to(directory)}"
            )


def _run_client(command: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    """Bound client-side output as well as guest memory and wall time."""
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as proc:
        assert proc.stdout is not None and proc.stderr is not None
        stdout, stderr = bytearray(), bytearray()
        try:
            with selectors.DefaultSelector() as streams:
                streams.register(proc.stdout, selectors.EVENT_READ, stdout)
                streams.register(proc.stderr, selectors.EVENT_READ, stderr)
                while streams.get_map():
                    ready = streams.select(max(0, deadline - time.monotonic()))
                    if not ready or time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired(command, timeout)
                    for key, _ in ready:
                        chunk = os.read(key.fd, 65536)
                        if not chunk:
                            streams.unregister(key.fd)
                            continue
                        key.data.extend(chunk)
                        if len(key.data) > 1024 * 1024:
                            raise SandboxError(
                                "Sandbox output exceeded 1 MiB per stream."
                            )
            status = proc.wait(timeout=max(0, deadline - time.monotonic()))
        finally:
            if proc.poll() is None:
                proc.kill()
        return subprocess.CompletedProcess(
            command,
            status,
            stdout.decode(errors="replace"),
            stderr.decode(errors="replace"),
        )


def run_isolated(
    argv: list[str],
    *,
    workspace: Path,
    timeout: int,
    skill: Path | None = None,
    bench: Path | None = None,
    network: str = "none",
    cwd: str = "/work",
    image: str | None = None,
    forward_env: tuple[str, ...] = (),
) -> subprocess.CompletedProcess[str]:
    """Run one command. Only the private task workspace and /tmp are writable."""
    image = image or os.environ.get("SKILL_DGM_SANDBOX_IMAGE", IMAGE)
    name = f"skill-dgm-{uuid.uuid4().hex}"
    command = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "--network",
        "none" if network != "allow" else "bridge",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=64",
        "--memory=256m",
        "--memory-swap=256m",
        "--cpus=1",
        "--ulimit",
        "fsize=33554432:33554432",
        "--log-driver=none",
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,size=64m,mode=1777",
        "--env",
        "HOME=/tmp",
        "--env",
        "PYTHONDONTWRITEBYTECODE=1",
        "--workdir",
        cwd,
    ]
    for source, dest, readonly in [
        (workspace, "/work", False),
        (skill, "/skill", True),
        (bench, "/bench", True),
    ]:
        if source is not None:
            # --mount uses CSV syntax. Reject delimiters to avoid changing mount options.
            source = source.resolve(strict=True)
            if any(c in str(source) for c in ',"\n\r'):
                raise SandboxError(f"Unsupported Docker mount path: {source}")
            command.extend(
                [
                    "--mount",
                    f"type=bind,src={source},dst={dest}"
                    + (",readonly" if readonly else ""),
                ]
            )
    if skill is not None:
        command.extend(["--env", "SKILL_DIR=/skill"])
    if bench is not None:
        command.extend(["--env", "BENCH_DIR=/bench"])
    for variable in forward_env:
        command.extend(["--env", variable])
    command.extend([image, *argv])
    try:
        result = _run_client(command, timeout)
    except FileNotFoundError as exc:
        raise SandboxError(
            "Skill execution requires a local Linux Docker daemon and CLI."
        ) from exc
    except (subprocess.TimeoutExpired, SandboxError, KeyboardInterrupt):
        # Killing the Docker client alone leaves the job running on the daemon.
        subprocess.run(
            ["docker", "rm", "-f", name], capture_output=True, timeout=15, check=False
        )
        check_workspace(workspace)
        raise
    if result.returncode == 125:
        raise SandboxError(
            f"Docker could not start the sandbox ({image}): {result.stderr.strip()}"
        )
    check_workspace(workspace)
    return result
