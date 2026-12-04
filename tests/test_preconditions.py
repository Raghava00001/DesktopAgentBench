"""Precondition files are (re)created from seeds before every run."""

from __future__ import annotations

from src.core.orchestrator import Orchestrator
from src.tasks.schema import Task


def _task(tmp_path, files, seeds, criteria_path):
    return Task(
        task_id="seed_test", category="text_editor", app="notepad", title="t", description="d",
        natural_language_instruction="i",
        preconditions={"files_required": files, "file_seeds": seeds},
        success_criteria=[{"type": "file_content_matches", "path": criteria_path, "expected": "x"}],
    )


def test_in_place_input_file_is_reset_to_seed(tmp_path):
    f = str(tmp_path / "data.txt")
    task = _task(tmp_path, [f], {f: "foo\n"}, f)
    (tmp_path / "data.txt").write_text("bar (left over from last run)")
    Orchestrator._clean_task_artifacts(task)
    Orchestrator._prepare_preconditions(task)
    assert (tmp_path / "data.txt").read_text() == "foo\n"


def test_dirs_images_and_nested_files(tmp_path):
    d = str(tmp_path / "Folder")
    img = str(tmp_path / "pic.png")
    nested = str(tmp_path / "Logs" / "a.log")
    task = _task(tmp_path, [d, img, nested], {nested: "alpha"}, str(tmp_path / "out.txt"))
    Orchestrator._prepare_preconditions(task)
    assert (tmp_path / "Folder").is_dir()
    assert (tmp_path / "pic.png").stat().st_size > 0
    assert (tmp_path / "Logs" / "a.log").read_text() == "alpha"


def test_corpus_has_at_least_50_valid_tasks():
    from pathlib import Path
    from src.tasks.loader import TaskLoader
    valid, errors = TaskLoader(Path("tasks")).validate_all()
    assert not errors and valid >= 50


def test_every_required_file_task_with_in_place_success_has_a_seed():
    """A task whose success path is also an input must seed it, or it can never pass."""
    from pathlib import Path
    from src.tasks.loader import TaskLoader
    for t in TaskLoader(Path("tasks")).load_all(None):
        inputs = set(t.preconditions.files_required)
        for c in t.success_criteria:
            if c.path in inputs and c.type.value != "file_exists":
                assert c.path in t.preconditions.file_seeds, t.task_id


def test_combined_clean_profile_does_not_duplicate_baseline():
    from src.core.config import ChaosProfileConfig
    from src.tasks.variant_generator import VariantGenerator
    t = Task(task_id="v", category="c", app="notepad", title="t", description="d",
             natural_language_instruction="i",
             success_criteria=[{"type": "clipboard_content", "expected": "x"}],
             chaos_compatibility=["popup"])
    gen = VariantGenerator(combined_profiles=[ChaosProfileConfig(profile_name="clean")],
                           generate_isolated=True)
    names = [v.variant_name for v in gen.generate(t)]
    assert names == ["clean", "popup"]
