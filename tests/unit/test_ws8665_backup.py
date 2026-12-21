"""The WS8665 backup script: it must refuse, and change nothing, unless every condition holds."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy/ws8665_backup/ws8665-backup"

# One stub for every external command: records the call, answers from FAKE_* variables.
STUB = f"""#!{sys.executable}
import json, os, sys
name = os.path.basename(sys.argv[0])
args = sys.argv[1:]
with open(os.environ["BACKUP_TEST_CALLS"], "a") as stream:
    stream.write(json.dumps({{"program": name, "args": args}}) + "\\n")
if name == "id":
    print(os.environ.get("FAKE_UID", "0"))
elif name == "findmnt":
    print(os.environ.get("FAKE_FSTYPE", "cifs"))
    with open(os.environ["BACKUP_TEST_PROBES"], "a") as stream:
        stream.write(args[-1] + "\\n")
elif name == "date":
    print(os.environ.get("FAKE_WEEKDAY", "1") if args == ["+%u"] else os.environ.get("FAKE_DAY", "15"))
elif name == "restic":
    if args[:2] == ["cat", "config"] and os.environ.get("FAKE_NO_REPOSITORY"):
        print("Fatal: wrong password or no key found", file=sys.stderr)
        sys.exit(1)
    if args[:1] == ["backup"] and os.environ.get("FAKE_BACKUP_FAILS"):
        sys.exit(3)
else:
    print(name + " output")
"""
COMMANDS = ["id", "findmnt", "date", "restic", "dpkg", "apt-mark", "systemctl", "manage-iocs"]


@pytest.fixture
def setup(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in COMMANDS:
        (bin_dir / name).write_text(STUB)
        (bin_dir / name).chmod(0o755)
    share = tmp_path / "mnt/vsi-db"
    share.mkdir(parents=True)
    password = tmp_path / "root/.restic/password"
    password.parent.mkdir(parents=True)
    password.write_text("not-a-real-password\n")
    exclude = tmp_path / "etc/ws8665-backup.exclude"
    exclude.parent.mkdir(parents=True)
    exclude.write_text("/home/ws8665-epics/data\n")
    venv = tmp_path / "venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "bin/python").write_text("#!/bin/sh\necho 'package==1.0'\n")
    (venv / "bin/python").chmod(0o755)
    settings = {
        "RESTIC_REPOSITORY": f"{share}/backup/ws8665-restic",
        "RESTIC_PASSWORD_FILE": str(password),
        "REQUIRED_FSTYPE": "cifs",
        "BACKUP_PATHS": f'"{tmp_path}/home {tmp_path}/etc"',
        "EXCLUDE_FILE": str(exclude),
        "STATE_DIR": str(tmp_path / "state"),
        "VENVS": f'"{venv} {tmp_path}/missing-venv"',
        "KEEP_DAILY": "14",
        "KEEP_WEEKLY": "8",
        "KEEP_MONTHLY": "12",
    }
    return {"tmp": tmp_path, "bin": bin_dir, "settings": settings, "password": password}


def run(setup, drop=(), **fake):
    tmp = setup["tmp"]
    conf = tmp / "ws8665-backup.conf"
    conf.write_text("".join(f"{k}={v}\n" for k, v in setup["settings"].items() if k not in drop))
    calls, probes = tmp / "calls.jsonl", tmp / "probes.txt"
    for path in (calls, probes):
        path.write_text("")
    env = {
        "PATH": f"{setup['bin']}:/usr/bin:/bin",
        "WS8665_BACKUP_CONF": str(conf),
        "BACKUP_TEST_CALLS": str(calls),
        "BACKUP_TEST_PROBES": str(probes),
        **{f"FAKE_{k.upper()}": v for k, v in fake.items()},
    }
    result = subprocess.run(["/bin/bash", str(SCRIPT)], env=env, capture_output=True, text=True)
    recorded = [json.loads(line) for line in calls.read_text().splitlines()]
    restic = [c["args"] for c in recorded if c["program"] == "restic"]
    return result, restic, probes.read_text().split()


def test_backs_up_then_applies_the_retention(setup):
    result, restic, probes = run(setup)
    assert result.returncode == 0, result.stderr
    tmp = setup["tmp"]
    assert restic[0] == ["cat", "config"]
    assert restic[1] == [
        "backup", "--one-file-system", "--tag", "nightly",
        "--exclude-file", str(tmp / "etc/ws8665-backup.exclude"),
        f"{tmp}/home", f"{tmp}/etc", str(tmp / "state"),
    ]  # fmt: skip
    assert restic[2] == [
        "forget", "--tag", "nightly", "--keep-daily", "14", "--keep-weekly", "8", "--keep-monthly", "12",
    ]  # fmt: skip
    assert len(restic) == 3  # no prune or check on an ordinary weekday
    # The repository folder does not exist yet: the mount is checked on the share it would be on.
    assert probes == [str(tmp / "mnt/vsi-db")]
    lists = (tmp / "state/python-environments.txt").read_text()
    assert "package==1.0" in lists and "no interpreter" in lists
    assert (tmp / "state/dpkg-selections.txt").read_text() == "dpkg output\n"


def test_prunes_on_sundays_and_checks_on_the_first(setup):
    result, restic, _ = run(setup, weekday="7", day="01")
    assert result.returncode == 0, result.stderr
    assert [args[0] for args in restic] == ["cat", "backup", "forget", "prune", "check"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"fake": {"uid": "1000"}}, "run as root"),
        ({"fake": {"fstype": "ext4"}}, "not on cifs"),
        ({"fake": {"fstype": ""}}, "not on cifs"),
        ({"fake": {"no_repository": "1"}}, "Fatal: wrong password or no key found"),
        ({"drop": ("RESTIC_REPOSITORY",)}, "RESTIC_REPOSITORY is not set"),
        ({"drop": ("KEEP_MONTHLY",)}, "KEEP_MONTHLY is not set"),
    ],
)
def test_refuses_without_backing_up(setup, change, message):
    result, restic, _ = run(setup, drop=change.get("drop", ()), **change.get("fake", {}))
    assert result.returncode != 0
    assert message in result.stderr
    assert not any(args[0] in ("backup", "forget", "prune", "check") for args in restic)
    assert not (setup["tmp"] / "state").exists()


def test_refuses_with_an_empty_password_file(setup):
    setup["password"].write_text("")
    result, restic, _ = run(setup)
    assert result.returncode != 0 and "password file" in result.stderr
    assert restic == []


def test_refuses_without_its_settings_file(setup):
    env = {"PATH": f"{setup['bin']}:/usr/bin:/bin", "WS8665_BACKUP_CONF": str(setup["tmp"] / "absent.conf")}
    env["BACKUP_TEST_CALLS"] = str(setup["tmp"] / "calls.jsonl")
    result = subprocess.run(["/bin/bash", str(SCRIPT)], env=env, capture_output=True, text=True)
    assert result.returncode != 0 and "settings file" in result.stderr


def test_a_failed_backup_stops_before_the_retention(setup):
    result, restic, _ = run(setup, backup_fails="1")
    assert result.returncode == 3
    assert [args[0] for args in restic] == ["cat", "backup"]
