import pytest


@pytest.mark.docker
def test_docker_marked_tests_are_skipped_without_a_daemon() -> None:
    """Runs only where a Docker daemon exists; elsewhere conftest skips it."""
    import subprocess

    assert subprocess.run(["docker", "info"], capture_output=True, check=False).returncode == 0
