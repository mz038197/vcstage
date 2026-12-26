"""tests/tested_before.py: a push to master runs no tests again when a pull request of this repo passed with the same files (VC-645).

Publish trusts this answer, so most of these tests are about a run that must not count."""

import pytest

import tested_before

REPO, TREE = "teacher/vcstage", "a" * 40
RUN = {"id": 7, "event": "pull_request", "status": "completed", "conclusion": "success", "path": ".github/workflows/tests.yml",
       "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO}}


class GitHub:
    """The two answers of the API: the artifacts with a name, and a run."""

    def __init__(self, *runs, artifact=None):
        self.runs = {run["id"]: run for run in runs}
        self.artifact = {"name": f"tested-{TREE}", "expired": False, **(artifact or {})}

    def __call__(self, path):
        if path == f"repos/{REPO}/actions/artifacts?name=tested-{TREE}&per_page=100":
            return {"artifacts": [{**self.artifact, "workflow_run": {"id": number}} for number in self.runs]}
        return self.runs[int(path.removeprefix(f"repos/{REPO}/actions/runs/"))]


def found(*runs, **more):
    return tested_before.run_with(TREE, REPO, GitHub(*runs, **more))


def test_a_passed_pull_request_of_this_repo_with_the_same_files_counts():
    assert found(RUN) == 7


@pytest.mark.parametrize("wrong", [
    {"head_repository": {"full_name": "stranger/vcstage"}},   # a fork
    {"head_repository": None},   # a fork that is deleted
    {"repository": {"full_name": "stranger/vcstage"}},
    {"event": "push"}, {"event": "workflow_dispatch"}, {"event": "pull_request_target"},
    {"conclusion": "failure"}, {"conclusion": "cancelled"}, {"conclusion": None, "status": "in_progress"},
    {"path": ".github/workflows/other.yml"},
], ids=str)
def test_another_run_does_not_count(wrong):
    assert found({**RUN, **wrong}) is None
    assert found({**RUN, **wrong}, {**RUN, "id": 8}) == 8   # and it does not hide a good one


@pytest.mark.parametrize("artifact", [{"name": f"tested-{'b' * 40}"}, {"expired": True}], ids=str)
def test_a_mark_of_other_files_or_an_old_mark_does_not_count(artifact):
    assert found(RUN, artifact=artifact) is None


def test_without_a_pull_request_the_tests_run():
    assert found() is None


@pytest.mark.parametrize("error", [OSError("no gh"), ValueError("not JSON"), KeyError("artifacts")], ids=repr)
def test_when_github_gives_no_answer_the_tests_run(error, capsys):
    def github(_path):
        raise error
    assert tested_before.answer(TREE, REPO, github) == "run="
    assert "the tests run" in capsys.readouterr().err


def test_the_answer_for_the_workflow_has_the_number_of_the_run():
    assert tested_before.answer(TREE, REPO, GitHub(RUN)) == "run=7"
