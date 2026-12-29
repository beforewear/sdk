"""Tests for the zero-account ``beforewear`` CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from beforewear import __version__
from beforewear.cli import main


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert f"beforewear {__version__}" in capsys.readouterr().out


def test_cli_offline_find_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["--offline", "find", "heavyweight", "black", "hoodie"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "vb-py-aop-hood" in out

    # Global flags also work when passed after the subcommand
    rc_json = main(["find", "hoodie", "--offline", "--json"])
    assert rc_json == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["garments"][0]["garment_id"] == "vb-py-aop-hood"


def test_cli_single_word_query_and_colour_inference(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Single-word query ("hoodie") searches instead of failing as an unknown garment ID
    look_dir = tmp_path / "single"
    rc = main(["look", "hoodie", "--offline", "--out", str(look_dir), "--view", "front"])
    assert rc == 0
    assert "AOP Hoodie (vb-py-aop-hood)" in capsys.readouterr().out
    assert (look_dir / "vb-py-aop-hood-m-front.jpg").is_file()

    # Dyed garment query ("cream cotton tee") preserves inferred colour into look() and filename
    colour_dir = tmp_path / "colour"
    rc_col = main(["--offline", "--out", str(colour_dir), "look", "cream cotton tee", "--views", "front"])
    assert rc_col == 0
    assert (colour_dir / "vb-ts-cotton-tee-m-cream-front.jpg").is_file()


def test_cli_offline_look_and_reference(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    look_dir = tmp_path / "look"
    rc = main(["--offline", "--out", str(look_dir), "look", "heavyweight black hoodie", "--views", "front", "back"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "AOP Hoodie (vb-py-aop-hood)" in out
    assert (look_dir / "vb-py-aop-hood-m-front.jpg").is_file()
    assert (look_dir / "vb-py-aop-hood-m-back.jpg").is_file()

    ref_dir = tmp_path / "ref"
    rc_ref = main(["--offline", "--out", str(ref_dir), "reference", "vb-py-aop-hood", "--size", "L"])
    assert rc_ref == 0
    ref_out = capsys.readouterr().out
    assert "Must stay unchanged:" in ref_out
    assert (ref_dir / "vb-py-aop-hood-l-front.jpg").is_file()
    assert (ref_dir / "vb-py-aop-hood-l-back.jpg").is_file()


def test_cli_unknown_garment_exits_nonzero(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["--offline", "look", "vb-does-not-exist"])
    assert rc == 1
    assert "beforewear:" in capsys.readouterr().err
