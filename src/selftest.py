import tempfile
from pathlib import Path

from src.core import runner, validate
from src.core.schema import Content, Item, Locator, Source


def test_norm():
    assert validate.norm(" a \n b ") == "ab"
    assert validate.quote_in_source("abc", "x abc y")
    assert not validate.quote_in_source("abd", "x abc y")
    print("norm/quote OK")


def test_schema():
    it = Item(
        item_id="t1",
        kind="text",
        source=Source(file="f", locator=Locator(chunk_id="c1")),
        content=Content(raw_quote="x"),
        dimensions=[],
    )
    assert it.kind == "text"
    assert it.validator.duplicate is False
    print("schema OK")


def test_runner_resume():
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "items.jsonl"
        fail = Path(td) / "failures.jsonl"

        def proc(x):
            return [
                Item(
                    item_id=f"t{x}",
                    kind="text",
                    source=Source(file="f"),
                    content=Content(raw_quote=f"q{x}"),
                    dimensions=[],
                )
            ]

        s1 = runner.run([1, 2, 3], lambda x: f"i{x}", proc, str(out), str(fail), workers=2, label="test")
        assert s1["items"] == 3, s1
        s2 = runner.run([1, 2, 3], lambda x: f"i{x}", proc, str(out), str(fail), workers=2, label="test")
        assert s2["todo"] == 0, s2
        lines = out.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 3
        print("runner/resume OK")


if __name__ == "__main__":
    test_norm()
    test_schema()
    test_runner_resume()
    print("selftest OK")
