"""Packaging + evaluation runner, end to end with a fake model client (no network)."""

import json
from pathlib import Path

import pytest

from labbench import package
from labbench.eval import conditions
from labbench.eval.run import done_keys, estimate, load_tasks, parse_json_object, run
from labbench.package import build_dataset
from labbench.schemas import PrivateTask, PublicTask, ValidationResult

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
        assert priv.validation is not None and priv.validation.status == "keep"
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
    fixed = estimate(tasks, {**MODEL, "image_tokens": {"fixed": 1000}}, "image", dataset)
    per_mpx = estimate(tasks, {**MODEL, "image_tokens": {"per_mpx": 1000}}, "image", dataset)
    text_only = e.input_tokens - 4 * 4930  # 1653x2339 px page = 4932 patch tokens
    assert abs(fixed.input_tokens - (text_only + 4 * 1000)) < 10
    assert abs(per_mpx.input_tokens - (text_only + 4 * 3867)) < 10  # 3.866 Mpx per page


def test_empty_reply_rows_are_retried_on_resume(tmp_path: Path):
    out = tmp_path / "run.jsonl"
    row = {"task_id": "t", "model": "m", "condition": "image", "raw_text": ""}
    out.write_text(json.dumps(row) + "\n")
    assert done_keys(out) == set()  # empty reply: ask again
    out.write_text(out.read_text() + json.dumps({**row, "raw_text": "{}"}) + "\n")
    assert done_keys(out) == {("t", "m", "image")}


def test_sweep_varies_one_knob_at_a_time(tmp_path: Path):
    tasks = build_dataset(
        n_records=1,
        seed=3,
        preset_name="medium_clean",
        data_dir=tmp_path,
        design="sweep",
        vary=["table_style", "dpi", "pages"],  # multi-page not supported yet: skipped
        set_name="s",
    )
    base = next(t for t in tasks if t.sweep_knob is None).knobs
    variants = {(t.sweep_knob, getattr(t.knobs, t.sweep_knob)) for t in tasks if t.sweep_knob}
    assert variants == {
        ("table_style", "ruled"),
        ("table_style", "zebra"),
        ("dpi", 200),
        ("dpi", 100),
    }
    for t in tasks:
        assert t.split == ("sweep" if t.sweep_knob else "main")
        if t.sweep_knob:  # exactly one knob differs from the baseline
            diff = {k for k, v in t.knobs.model_dump().items() if v != base.model_dump()[k]}
            assert diff == {t.sweep_knob}
    assert len(list((tmp_path / "tasks" / "s" / "public").glob("*.json"))) == len(tasks)
    assert not (tmp_path / "tasks" / "public").exists()  # sets don't touch the default folder


def test_dropped_tasks_are_listed_not_written(tmp_path: Path, monkeypatch):
    def drop_flags(manifest, task, **_):
        if task.qtype == "flag_lookup":
            return ValidationResult(status="drop", reasons=["test drop"])
        return ValidationResult(status="keep")

    monkeypatch.setattr(package, "validate_task", drop_flags)
    kept = build_dataset(n_records=2, seed=0, preset_name="easy", data_dir=tmp_path)
    assert {t.qtype for t in kept} == {"value_lookup"}
    dropped = (tmp_path / "tasks" / "dropped.jsonl").read_text().splitlines()
    assert len(dropped) == 2 and all("test drop" in line for line in dropped)
    assert len(list((tmp_path / "tasks" / "public").glob("*.json"))) == 2


def test_run_stops_at_the_first_spending_limit_error(dataset: Path, tmp_path: Path):
    from openai import APIError

    class BrokeClient(FakeClient):
        def chat(self, model, messages):
            if self.calls >= 1:  # first call succeeds, then the key runs dry
                self.calls += 1
                err = APIError.__new__(APIError)  # what the SDK raises for HTTP 402
                err.status_code = 402
                raise err
            return super().chat(model, messages)  # counts the call

    tasks = load_tasks(dataset / "tasks" / "public")
    client = BrokeClient()
    written, failed, _ = run(
        client, tasks, [MODEL], ["image"], tmp_path / "r.jsonl", budget_usd=1.0, data_dir=dataset
    )
    assert (written, failed, client.calls) == (1, 1, 2)  # no calls after the 402
