"""Packaging + evaluation runner, end to end with a fake model client (no network)."""

import json
from pathlib import Path

import pytest

from labbench.eval import conditions
from labbench.eval.run import done_keys, estimate, load_tasks, parse_json_object, run
from labbench.package import build_dataset
from labbench.schemas import PrivateTask, PublicTask

MODEL = {"id": "fake/model", "label": "fake", "price_in_per_m": 1.0, "price_out_per_m": 2.0}


@pytest.fixture(scope="module")
def dataset(tmp_path_factory) -> Path:
    data = tmp_path_factory.mktemp("data")
    build_dataset(n_records=2, seed=0, preset_name="easy", data_dir=data)
    return data


def test_public_private_split(dataset: Path):
    public = sorted((dataset / "tasks" / "public").glob("*.json"))
    private = sorted((dataset / "tasks" / "private").glob("*.json"))
    assert len(public) == len(private) == 4
    assert [p.name for p in public] == [p.name for p in private]
    for pub_path, priv_path in zip(public, private, strict=True):
        pub = json.loads(pub_path.read_text())
        assert set(pub) == set(PublicTask.model_fields)  # nothing extra leaks
        priv = PrivateTask.model_validate_json(priv_path.read_text())
        assert priv.validation is None  # validator arrives in Phase 2
    assert (dataset / "tasks" / "manifest.csv").read_text().count("\n") == 5


def test_refuses_to_mix_with_stale_tasks(dataset: Path):
    with pytest.raises(SystemExit):
        build_dataset(n_records=1, seed=0, preset_name="easy", data_dir=dataset)


def test_image_messages_contain_only_public_content(dataset: Path):
    task = load_tasks(dataset / "tasks" / "public")[0]
    msgs = conditions.build_messages(task, "image", data_dir=dataset)
    user = msgs[1]["content"]
    assert user[0]["image_url"]["url"].startswith("data:image/png;base64,")
    text = user[-1]["text"]
    assert task.question in text and task.task_id not in text
    with pytest.raises(NotImplementedError):
        conditions.build_messages(task, "none")


@pytest.mark.parametrize(
    "text,expected",
    [
        ('{"flag": "H"}', {"flag": "H"}),
        ('```json\n{"value": 5.6, "unit": "%"}\n```', {"value": 5.6, "unit": "%"}),
        ('<think>maybe {"flag": "L"}</think>Answer: {"flag": "H"}', {"flag": "H"}),
        ('The value is {not json} then {"value": 1, "unit": "U/L"}', {"value": 1, "unit": "U/L"}),
        ("no idea", None),
    ],
)
def test_parse_json_object(text, expected):
    parsed, err = parse_json_object(text)
    assert parsed == expected
    assert (err is None) == (expected is not None)


class FakeClient:
    def __init__(self):
        self.calls = 0

    def chat(self, model, messages):
        self.calls += 1
        return {
            "text": '{"flag": "none"}',
            "input_tokens": 1000,
            "output_tokens": 10,
            "latency_s": 0.1,
            "cost_usd": 0.01,
            "cached": False,
            "hash": "h",
        }


def test_run_is_resumable_and_respects_budget(dataset: Path, tmp_path: Path):
    tasks = load_tasks(dataset / "tasks" / "public")
    out = tmp_path / "run.jsonl"
    client = FakeClient()

    written, failed, spent = run(
        client, tasks, [MODEL], ["image"], out, budget_usd=0.025, data_dir=dataset
    )
    assert (written, failed) == (3, 0) and spent == pytest.approx(0.03)  # stops once budget hit

    written, _, _ = run(client, tasks, [MODEL], ["image"], out, budget_usd=1.0, data_dir=dataset)
    assert written == 1 and client.calls == 4  # only the missing task is called
    assert len(done_keys(out)) == 4


def test_estimate_counts_image_tokens(dataset: Path):
    tasks = load_tasks(dataset / "tasks" / "public")
    e = estimate(tasks, MODEL, "image", dataset)
    assert e.calls == 4 and e.input_tokens > 4 * 4000  # a 200-dpi A4 page is ~4.9k patch tokens


def test_empty_reply_rows_are_retried_on_resume(tmp_path: Path):
    out = tmp_path / "run.jsonl"
    row = {"task_id": "t", "model": "m", "condition": "image", "raw_text": ""}
    out.write_text(json.dumps(row) + "\n")
    assert done_keys(out) == set()  # empty reply: ask again
    out.write_text(out.read_text() + json.dumps({**row, "raw_text": "{}"}) + "\n")
    assert done_keys(out) == {("t", "m", "image")}
