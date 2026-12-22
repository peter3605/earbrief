"""``box/deploy-box.sh``'s staging step and the staging compose file (EAR-64).

The script runs under bash in a temp ``APP_DIR`` with stub ``docker``, ``aws``, ``flock``,
``stat`` and ``timeout`` first on ``PATH``. Each stub appends its argv to one log, so the tests
assert what ran and in what order. ``EB_DEPLOY_EXTRACTED`` and ``EB_DEPLOY_LOCKED`` skip step 0.
No AWS, no Docker, no network; the stubs avoid GNU-only options so this runs on macOS and Linux.

Covers: staging unconfigured (no staging command, step 1 as before); a passing check
(reset, migrate, worker, web, probe, down, all before production); a failing worker or probe
(production untouched, ``down -v`` still runs, alert with ``-e NTFY_TOPIC`` and no topic in argv,
non-zero exit naming the step); an SSM read error; ``SKIP_ONCE``; and the staging compose file's
forced fake providers, blank topic, no ``container_name``, no ``edge`` network.
"""

from __future__ import annotations

import os
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "box" / "deploy-box.sh"
STAGING_COMPOSE = ROOT / "box" / "docker-compose.staging.yml"
SHA = "abc1234def"
IMAGE = f"426433020884.dkr.ecr.us-east-1.amazonaws.com/earbrief-api:{SHA}"
TOPIC = "TOPICVALUE-secret"

DOCKER = r"""#!/usr/bin/env bash
echo "docker $*" >> "$STUB_LOG"
case "$*" in
  *"python -m earbrief.staging alert"*)
    # Records whether the topic reached compose's environment, never the value.
    if [ -n "${NTFY_TOPIC:-}" ] && [ "$NTFY_TOPIC" = "$STUB_TOPIC" ]; then
      echo "alert-env topic-present" >> "$STUB_LOG"
    fi
    exit "${STUB_ALERT_RC:-0}" ;;
esac
if [ -n "${STUB_FAIL_STEP:-}" ]; then
  case "$*" in *"run --rm -T $STUB_FAIL_STEP"*) exit 1 ;; esac
fi
case "$*" in
  *"up -d --wait"*) exit "${STUB_WEB_RC:-0}" ;;
  *"run --rm -T worker worker --date"*)
    echo "some output"
    echo "${STUB_WORKER_LAST:-status=published}"
    exit "${STUB_WORKER_RC:-0}" ;;
  *"exec -T web python -m earbrief.staging probe"*) exit "${STUB_PROBE_RC:-0}" ;;
esac
exit 0
"""

AWS = r"""#!/usr/bin/env bash
echo "aws $* region=${AWS_REGION:-unset}" >> "$STUB_LOG"
tab=$'\t'
case "$*" in
  *"get-parameters-by-path --path /earbrief/staging "*"Parameters[].Name"*)
    [ -n "${STUB_STAGING_ERR:-}" ] && exit 1
    if [ -n "${STUB_STAGING:-}" ]; then
      printf '/earbrief/staging/DATABASE_URL\t/earbrief/staging/FEED_TOKEN\n'
    fi
    exit 0 ;;
  *"get-parameters-by-path --path /earbrief/staging "*)
    if [ -n "${STUB_STAGING_NO_TOKEN:-}" ]; then
      printf 'DATABASE_URL\t%s\n' 'postgres://stg/earbrief_staging'
    else
      printf 'DATABASE_URL\t%s\nFEED_TOKEN\t%s\n' 'postgres://stg/earbrief_staging' 'stgtok'
    fi
    exit 0 ;;
  *"get-parameters-by-path --path /earbrief "*)
    for k in DATABASE_URL LLM_API_KEY TTS_API_KEY FEED_TOKEN ADMIN_TOKEN LISTEN_SALT NTFY_TOPIC; do
      printf '/earbrief/%s\t%s\n' "$k" "v-$k"
    done
    exit 0 ;;
  *"get-parameter --name /earbrief/NTFY_TOPIC"*) echo "$STUB_TOPIC"; exit 0 ;;
esac
exit 0
"""


@dataclass
class Result:
    code: int
    out: str
    err: str
    log: list[str]
    app: Path

    def index(self, needle: str) -> int:
        for i, line in enumerate(self.log):
            if needle in line:
                return i
        raise AssertionError(f"{needle!r} not in log:\n" + "\n".join(self.log))

    def has(self, needle: str) -> bool:
        return any(needle in line for line in self.log)


@pytest.fixture
def box(tmp_path: Path):
    app = tmp_path / "app"
    (app / "audio").mkdir(parents=True)
    (app / ".env").write_text("SENTINEL\n")
    stubs = tmp_path / "bin"
    stubs.mkdir()

    def stub(name: str, body: str) -> None:
        path = stubs / name
        path.write_text(body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    stub("docker", DOCKER)
    stub("aws", AWS)
    stub("flock", "#!/usr/bin/env bash\nexit 0\n")
    stub("stat", "#!/usr/bin/env bash\necho 10001\n")
    stub(
        "timeout",
        '#!/usr/bin/env bash\n[ -n "${STUB_TIMEOUT_LOG:-}" ] && echo "$*" >> "$STUB_TIMEOUT_LOG"\n'
        'shift\nexec "$@"\n',
    )
    log = tmp_path / "stub.log"
    log.write_text("")

    def run(**env: str) -> Result:
        full = {
            "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(tmp_path),
            "APP_DIR": str(app),
            "IMAGE": IMAGE,
            "EB_DEPLOY_EXTRACTED": SHA,
            "EB_DEPLOY_LOCKED": "1",
            "STUB_LOG": str(log),
            "STUB_TOPIC": TOPIC,
            **env,
        }
        proc = subprocess.run(
            ["bash", str(SCRIPT)], env=full, capture_output=True, text=True, timeout=60
        )
        lines = log.read_text().splitlines()
        return Result(proc.returncode, proc.stdout, proc.stderr, lines, app)

    return run


def is_staging(line: str) -> bool:
    return line.startswith("docker") and "docker-compose.staging.yml" in line


def is_production(line: str) -> bool:
    return line.startswith("docker") and "docker-compose.box.yml" in line


def test_unconfigured_runs_no_staging_command(box) -> None:
    r = box()
    assert r.code == 0, r.err
    assert "staging: not configured" in r.out
    assert not any(is_staging(line) for line in r.log)
    assert r.has("docker-compose.box.yml --profile oneshot run --rm oneshot")
    assert (r.app / ".env").read_text() != "SENTINEL\n"
    assert not (r.app / "staging").exists()


def test_passing_check_runs_in_order_before_production(box) -> None:
    r = box(STUB_STAGING="1")
    assert r.code == 0, r.err
    order = [
        r.index(" run --rm -T reset"),
        r.index(" run --rm -T migrate"),
        r.index(" run --rm -T worker worker --date"),
        r.index(" up -d --wait --wait-timeout 120 web"),
        r.index(" exec -T web python -m earbrief.staging probe --date"),
        r.index(" down -v --remove-orphans"),
    ]
    assert order == sorted(order)
    first_prod = min(i for i, line in enumerate(r.log) if is_production(line))
    assert order[-1] < first_prod
    assert not r.has("python -m earbrief.staging alert")
    staging_env = r.app / "staging" / ".env"
    assert stat.S_IMODE(staging_env.stat().st_mode) == 0o600
    text = staging_env.read_text()
    assert "FEED_TOKEN='stgtok'" in text and f"EARBRIEF_IMAGE='{IMAGE}'" in text
    # Staging commands never read production's .env.
    for line in r.log:
        if is_staging(line):
            assert "--project-directory" in line and "staging/.env" in line


def assert_failed_before_production(r: Result, step: str) -> None:
    assert r.code != 0
    assert f"staging check failed at {step}; production untouched" in r.err
    assert not any(is_production(line) for line in r.log)
    assert (r.app / ".env").read_text() == "SENTINEL\n"
    assert r.has(" down -v --remove-orphans")
    alert = r.log[r.index("python -m earbrief.staging alert")]
    assert "-e NTFY_TOPIC" in alert and f"--step {step}" in alert and f"--sha {SHA}" in alert
    assert not any(TOPIC in line for line in r.log)
    assert TOPIC not in r.out + r.err


def test_failing_worker(box) -> None:
    r = box(STUB_STAGING="1", STUB_WORKER_RC="1")
    assert_failed_before_production(r, "worker")
    assert not r.has("up -d --wait")


def test_worker_exit_zero_but_not_published(box) -> None:
    r = box(STUB_STAGING="1", STUB_WORKER_LAST="status=failed stage=script")
    assert_failed_before_production(r, "worker")


def test_failing_probe(box) -> None:
    r = box(STUB_STAGING="1", STUB_PROBE_RC="1")
    assert_failed_before_production(r, "probe")


def test_ssm_read_error_fails_the_deploy(box) -> None:
    r = box(STUB_STAGING_ERR="1")
    assert r.code != 0
    assert "could not read SSM /earbrief/staging" in r.err
    assert "not configured" not in r.out
    assert not any(line.startswith("docker") for line in r.log)
    assert (r.app / ".env").read_text() == "SENTINEL\n"


def test_skip_once(box, tmp_path: Path) -> None:
    (tmp_path / "app" / "staging").mkdir()
    marker = tmp_path / "app" / "staging" / "SKIP_ONCE"
    marker.write_text("")
    r = box(STUB_STAGING="1")
    assert r.code == 0, r.err
    assert "STAGING CHECK SKIPPED" in r.out
    assert not marker.exists()
    assert not any(is_staging(line) for line in r.log)
    assert r.has("docker-compose.box.yml --profile oneshot run --rm oneshot")


# --- the staging compose file ------------------------------------------------


@pytest.fixture(scope="module")
def compose() -> dict:
    return yaml.safe_load(STAGING_COMPOSE.read_text())


def test_compose_forces_fakes_and_blank_topic(compose: dict) -> None:
    assert compose["name"] == "earbrief-staging"
    services = compose["services"]
    assert set(services) == {"web", "reset", "migrate", "worker"}
    for name, svc in services.items():
        env = svc["environment"]
        assert env["LLM_PROVIDER"] == "fake" and env["TTS_PROVIDER"] == "fake", name
        assert env["LOCAL_SEGMENT"] == "off" and env["EARBRIEF_STAGING"] == "1", name
        assert env["LLM_FALLBACK_PROVIDER"] == "", name
        assert env["NTFY_TOPIC"] == "", name
        # From an empty database the fake usage prices over the ordinary cap (72.5 cents).
        assert int(env["DAILY_SPEND_CAP_CENTS"]) >= 1000, name
        assert "container_name" not in svc, name
        assert "networks" not in svc, name
        assert "LLM_API_KEY" not in env and "TTS_API_KEY" not in env
    assert "networks" not in compose
    assert "edge" not in STAGING_COMPOSE.read_text().replace("# ", "").split("services:")[1]
    assert services["web"].get("profiles") is None
    for name in ("reset", "migrate", "worker"):
        assert services[name]["profiles"] == ["oneshot"]


# --- added by the tester (EAR-64) ---------------------------------------------


def test_alert_gets_the_topic_by_environment(box) -> None:
    """``-e NTFY_TOPIC`` only works if the value is in compose's environment."""
    r = box(STUB_STAGING="1", STUB_WORKER_RC="1")
    assert_failed_before_production(r, "worker")
    assert r.index("alert-env topic-present") == r.index("python -m earbrief.staging alert") + 1


@pytest.mark.parametrize("failing", ["reset", "migrate"])
def test_failing_reset_or_migrate_stops_before_worker(box, failing: str) -> None:
    r = box(STUB_STAGING="1", STUB_FAIL_STEP=failing)
    assert_failed_before_production(r, failing)
    assert not r.has("run --rm -T worker worker")
    assert not r.has("up -d --wait")
    if failing == "migrate":
        assert r.index(" run --rm -T reset") < r.index(" run --rm -T migrate")


def test_staging_missing_feed_token_fails_at_render(box) -> None:
    """Spec: FEED_TOKEN unset with the check on fails ("missing from SSM"), production untouched."""
    r = box(STUB_STAGING="1", STUB_STAGING_NO_TOKEN="1")
    assert r.code != 0
    assert "missing from SSM /earbrief/staging: FEED_TOKEN" in r.err
    assert "staging check failed at render; production untouched" in r.err
    assert not any(is_production(line) for line in r.log)
    assert (r.app / ".env").read_text() == "SENTINEL\n"
    assert not r.has("run --rm -T reset")
    assert r.has(" down -v --remove-orphans")
    assert r.has("--step render")
    assert not any(TOPIC in line for line in r.log)


def test_worker_and_probe_share_one_date_and_timeouts(box, tmp_path: Path) -> None:
    tlog = tmp_path / "timeout.log"
    r = box(STUB_STAGING="1", STUB_TIMEOUT_LOG=str(tlog))
    assert r.code == 0, r.err
    worker = r.log[r.index(" run --rm -T worker worker --date")]
    probe = r.log[r.index("exec -T web python -m earbrief.staging probe --date")]
    wdate = worker.split("--date ")[1].split()[0]
    pdate = probe.split("--date ")[1].split()[0]
    assert wdate == pdate
    assert len(wdate) == 10 and wdate[4] == "-" and wdate[7] == "-"
    limits = {}
    for line in tlog.read_text().splitlines():
        for step in ("reset", "migrate", "worker worker", "web python", "--wait", "down -v"):
            if step in line:
                limits[step] = line.split()[0]
    assert limits == {
        "reset": "180",
        "migrate": "180",
        "worker worker": "600",
        "--wait": "180",
        "web python": "180",
        "down -v": "180",
    }


# --- fix round 1 (EAR-64 review) ----------------------------------------------


def test_every_aws_call_has_a_region(box) -> None:
    for env in ({}, {"STUB_STAGING": "1", "STUB_WORKER_RC": "1"}):
        r = box(**env)
        aws = [line for line in r.log if line.startswith("aws ")]
        assert aws and not any(line.endswith("region=unset") for line in aws)
        assert all(line.endswith("region=us-east-1") for line in aws)


def test_alert_needs_no_staging_env_file(box) -> None:
    r = box(STUB_STAGING="1", STUB_STAGING_NO_TOKEN="1")
    alert = r.log[r.index("python -m earbrief.staging alert")]
    assert alert.startswith("docker run --rm -e NTFY_TOPIC ")
    assert "--env-file" not in alert and "docker-compose" not in alert
    assert "--step render" in alert


@pytest.mark.parametrize("step", ["web", "probe"])
def test_web_logs_printed_before_down_on_web_or_probe_failure(box, step: str) -> None:
    env = {"STUB_WEB_RC": "1"} if step == "web" else {"STUB_PROBE_RC": "1"}
    r = box(STUB_STAGING="1", **env)
    assert_failed_before_production(r, step)
    assert r.index("logs --no-color --tail=80 web") < r.index(" down -v --remove-orphans")


def test_no_web_logs_for_worker_failure(box) -> None:
    r = box(STUB_STAGING="1", STUB_WORKER_RC="1")
    assert not r.has("logs --no-color")


# --- added by the tester, fix round 1 -------------------------------------------


def test_render_failure_alert_uses_the_image_and_topic_with_no_staging_env(box) -> None:
    """First deploy after the parameter is added, FEED_TOKEN forgotten: no staging .env exists,
    yet the alert is a plain ``docker run`` of the image being deployed and gets the topic."""
    r = box(STUB_STAGING="1", STUB_STAGING_NO_TOKEN="1")
    assert r.code != 0
    assert not (r.app / "staging" / ".env").exists()
    i = r.index("python -m earbrief.staging alert")
    alert = r.log[i]
    assert alert.startswith(
        f"docker run --rm -e NTFY_TOPIC {IMAGE} python -m earbrief.staging alert"
    )
    assert f"--sha {SHA}" in alert and "--step render" in alert
    assert r.log[i + 1] == "alert-env topic-present"
    assert not any(TOPIC in line for line in r.log)
    assert TOPIC not in r.out + r.err
    assert (r.app / ".env").read_text() == "SENTINEL\n"


def test_failed_alert_does_not_change_the_outcome(box) -> None:
    r = box(STUB_STAGING="1", STUB_WORKER_RC="1", STUB_ALERT_RC="1")
    assert_failed_before_production(r, "worker")
    assert "the staging alert was not sent" in r.err


def test_preset_aws_region_is_kept(box) -> None:
    r = box(STUB_STAGING="1", AWS_REGION="eu-west-1")
    assert r.code == 0, r.err
    aws = [line for line in r.log if line.startswith("aws ")]
    assert aws and all(line.endswith("region=eu-west-1") for line in aws)
