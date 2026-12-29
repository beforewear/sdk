"""The client's calls against the stand-in server, which answers in the hosted server's shapes."""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

import httpx
import pytest

from beforewear import Client, NotAuthorized, NotEnoughFunds, Refused
from beforewear.standin import StandIn

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture
def bw(tmp_path: Path) -> Client:
    return Client(out_dir=tmp_path)


def test_a_garment_is_dressed_shown_and_exported(bw: Client, tmp_path: Path) -> None:
    hoodie = bw.garments.get("vb-py-aop-hood")
    assert [s.size for s in hoodie.sizes] == ["XS", "S", "M", "L", "XL", "2XL"]
    lemons = bw.presets.list(kind="pattern")[0]

    design = bw.designs.create(hoodie.id, "l", "Club kit", preset=lemons.id)
    assert (design.size, design.base_colour, design.layers[0].kind) == ("L", "#1f2a44", "print")
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"\x89PNG a logo")
    design = bw.designs.place(design.id, "front", artwork=logo, width_cm=24)
    design = bw.designs.place(design.id, "left sleeve", text="CLUB", rotate=True)
    word = design.layers[-1]
    assert (word.kind, word.area, word.rotate, word.width_cm) == ("lettering", "left sleeve", True, 20.0)
    design = bw.designs.place(design.id, layer=word.id, y=0.6, colour="cream")
    assert (design.layers[-1].y, design.layers[-1].colour) == (0.6, "#e9e4d6")
    design = bw.designs.remove(design.id, design.layers[0].id)
    assert [layer.kind for layer in design.layers] == ["artwork", "lettering"]
    assert design.say == 'navy base. my logo on the front, 24 cm wide. "CLUB" on the left sleeve, 20 cm wide'

    shots = bw.mockups.render(design.id, views=["front", "side"])
    assert [(p.model, p.view) for p in shots.pictures] == [("male", "front"), ("male", "side")]
    assert all(Path(p.path).read_bytes().startswith(b"\xff\xd8") for p in shots.pictures)
    files = bw.designs.export(design.id)
    with zipfile.ZipFile(files.path) as archive:
        assert "README.txt" in archive.namelist()
    assert files.files[0].piece == "front"

    assert [d.id for d in bw.designs.list()] == [design.id]
    bw.designs.delete(design.id)
    assert bw.designs.list() == []


def test_the_generator_draws_and_charges_the_balance(bw: Client) -> None:
    design = bw.designs.create("vb-py-aop-hood", "M", "Drawn")
    before = bw.balance.get().balance_cents
    drawn = bw.designs.wait(bw.designs.generate(design.id, "lemon groves"))
    assert drawn.layers[-1].kind == "generated" and "front" in drawn.layers[-1].areas
    assert bw.balance.get().balance_cents == before - 35


def test_each_refusal_is_its_own_error(bw: Client, tmp_path: Path) -> None:
    with pytest.raises(NotAuthorized):
        Client("vbl_pat_someone_else", transport=httpx.MockTransport(StandIn())).garments.list()
    with pytest.raises(NotAuthorized):
        Client("", transport=httpx.MockTransport(StandIn()))
    with pytest.raises(Refused, match="garment not found"):
        bw.garments.get("vb-unknown")
    design = bw.designs.create("vb-py-aop-hood", "M", "Kit")
    with pytest.raises(Refused, match="An area is one of"):
        bw.designs.place(design.id, "hood", text="A")
    with pytest.raises(Refused, match="exactly one"):
        bw.designs.place(design.id, "front")
    with pytest.raises(FileNotFoundError):
        bw.designs.place(design.id, "front", artwork=tmp_path / "missing.png")
    poor = StandIn()
    poor.balance_cents = 0
    broke = Client(StandIn.TOKEN, transport=httpx.MockTransport(poor))
    with pytest.raises(NotEnoughFunds, match="balance is \\$0.00"):
        broke.designs.generate(broke.designs.create("vb-py-aop-hood", "M", "Kit").id, "words")


@pytest.mark.parametrize("example", ["dress_a_garment.py", "generate.py"])
def test_the_examples_run_as_written(example: str) -> None:
    done = subprocess.run([sys.executable, str(REPO / "examples" / example)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert "mockup male front" in done.stdout


def test_the_readme_example_runs_as_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    readme = (REPO / "README.md").read_text()
    example = readme.split("```python\n", 1)[1].split("```", 1)[0]
    exec(compile(example, "README.md", "exec"), {})


def test_a_build_is_asked_for_with_a_local_pattern_held_and_cancelled(bw: Client, tmp_path: Path) -> None:
    pattern = tmp_path / "boxy_tee.dxf"
    pattern.write_bytes(b"0\nSECTION\n0\nEOF\n")

    build = bw.builds.request(
        "Boxy tee", sizes=["m", "S"], cap=10, pattern=pattern, chart="https://example.com/chart.pdf"
    )

    assert (build.garment, build.state, build.sizes, build.held_cents) == ("boxy-tee", "requested", ["S", "M"], 1000)
    assert sorted(build.files) == ["chart", "pattern"]
    assert build.files["pattern"][0].name == "boxy_tee.dxf"
    assert build.status.kind == "building"
    assert bw.balance.get().balance_cents == 1500
    assert [b.id for b in bw.builds.list()] == [build.id]
    assert bw.builds.fabrics() == ["poly_fleece_250", "cotton_jersey_combed_142"]
    assert (build.fabric, build.fabric_name) == ("poly_fleece_250", "Polyester fleece, smooth face")

    assert bw.builds.cancel(build.id).state == "cancelled"
    assert bw.balance.get().balance_cents == 2500
    with pytest.raises(Refused, match="already ended"):
        bw.builds.cancel(build.id)
    with pytest.raises(NotEnoughFunds, match="the balance is"):
        bw.builds.request("Boxy tee", sizes=["M"], cap=30, pattern=pattern)
    with pytest.raises(Refused, match="Add your sewing pattern"):
        bw.builds.request("Boxy tee", sizes=["M"], cap=10)


def test_a_build_is_asked_for_in_the_persons_words_priced_first(bw: Client, tmp_path: Path) -> None:
    patterns = []
    for size in ("XS", "XXL"):
        patterns.append(tmp_path / f"boxy_tee_{size}.dxf")
        patterns[-1].write_bytes(b"0\nSECTION\n0\nEOF\n")

    price = bw.builds.price(["2xl", "XS"])
    assert (price.sizes, price.about_cents, price.cap_dollars) == (["XS", "2XL"], 1234, 20)
    assert price.said == "About $12.34 for 2 sizes, about 30 min"

    words = "A women's boxy tee, printed all over. Drop shoulder, cropped."
    build = bw.builds.request(words, pattern=patterns)
    assert (build.name, build.garment, build.sizes, build.computer) == (
        "Women's boxy tee", "womens-boxy-tee", ["XS", "2XL"], "a10g",
    )  # fmt: skip
    assert (build.note, build.held_cents, build.questions) == (words, 2000, [])
    assert bw.balance.get().balance_cents == 500
    with pytest.raises(Refused, match="not waiting for an answer"):
        bw.builds.answer(build.id, "Inches")
    with pytest.raises(Refused, match="once its build has ended"):
        bw.builds.send(build.id, pattern=patterns[1])
    assert bw.builds.cancel(build.id).state == "cancelled"
    with pytest.raises(Refused, match="No size of this build waits for a file"):
        bw.builds.send(build.id, pattern=patterns[1], sizes=["2XL"], cap=10)

    with pytest.raises(Refused, match="Say which sizes"):
        bw.builds.request("A boxy tee", pattern=_plain(tmp_path))
    with pytest.raises(Refused, match="Say what the person wants built"):
        bw.builds.request(" ", pattern=patterns)


def test_a_build_is_asked_in_a_colour_and_its_ribs_own(bw: Client, tmp_path: Path) -> None:
    build = bw.builds.request(
        "A boxy tee, direct to garment", sizes=["M"], cap=10, pattern=_plain(tmp_path),
        colour={"name": "Forest", "hex": "#2F4A33"}, rib="#b8b9b4",
    )  # fmt: skip
    assert build.technique == "dtg"
    assert build.colour.model_dump() == {"name": "Forest", "hex": "#2f4a33"}
    assert build.rib.hex == "#b8b9b4"
    same = bw.builds.request(
        "A tee, dtg", sizes=["M"], cap=1, pattern=_plain(tmp_path), colour="#151515", rib="#151515"
    )
    assert same.rib is None
    plain = bw.builds.request("A plain tee, dtg", sizes=["M"], cap=10, pattern=_plain(tmp_path))
    assert (plain.colour, plain.rib) == (None, None)

    with pytest.raises(Refused, match="give its print a background"):
        bw.builds.request("A boxy tee", sizes=["M"], cap=1, pattern=_plain(tmp_path), colour="#151515")
    with pytest.raises(Refused, match="a colour before its rib"):
        bw.builds.request("A tee, dtg", sizes=["M"], cap=1, pattern=_plain(tmp_path), rib="#b8b9b4")


def test_an_all_over_prints_rib_is_its_print_s(bw: Client) -> None:
    design = bw.designs.create("vb-py-aop-hood", "M", "Club kit", base_colour="navy")
    assert design.pieces == {}
    with pytest.raises(Refused, match="give its print a background"):
        bw.designs.update(design.id, rib="cream")
    with pytest.raises(Refused, match="give its print a background"):
        bw.designs.create("vb-py-aop-hood", "M", "Club kit", rib="cream")


def _plain(tmp_path: Path) -> Path:
    plain = tmp_path / "boxy_tee.dxf"
    plain.write_bytes(b"0\nSECTION\n0\nEOF\n")
    return plain


def test_a_build_reads_the_file_a_refused_size_waits_for() -> None:
    from beforewear import Build

    # an ended build as the hosted server sends it, with a size refused for its sleeve
    build = Build.model_validate(
        {
            "id": "b1", "garment": "womens-boxy-tee", "name": "Women's boxy tee", "start": "pattern",
            "computer": "a10g", "cap_cents": 1000, "state": "built", "sizes": ["S", "2XL"],
            "stages": [
                {"name": "Size S", "state": "done", "said": "Ready for your review", "step": "handed_over"},
                {"name": "Size 2XL", "state": "refused", "said": "Its pattern has no sleeve piece.", "step": "refused",
                 "reached": "pattern", "send": "the 2XL sleeve piece"},
            ],
            "to_send": {"sizes": ["2XL"], "cents": 617, "seconds": 892, "cap_cents": 1000},
            "follows": None, "followed_by": None, "earlier": [],
        }
    )  # fmt: skip
    assert [stage.send for stage in build.stages] == [None, "the 2XL sleeve piece"]
    assert (build.to_send.sizes, build.to_send.cap_cents) == (["2XL"], 1000)


def test_the_fabrics_are_listed_each_with_its_swatch_and_a_garment_opens_its_own(bw: Client) -> None:
    fabrics = bw.fabrics.list()
    assert [f.id for f in fabrics if f.buildable] == bw.builds.fabrics()
    fleece = fabrics[0]
    assert (fleece.name, fleece.fibres, fleece.gsm, fleece.garments) == (
        "Polyester fleece, smooth face",
        [("polyester", 100)],
        250,
        1,
    )
    assert fleece.swatch["384"].endswith("/studio/files/fabrics/poly_fleece_250-384.webp")

    hoodie = bw.garments.get("vb-py-aop-hood")
    page = bw.fabrics.get(hoodie.fabric_page)
    assert page.garments == ["vb-py-aop-hood"] and not page.profile
    assert (page.sewn.profile, page.sewn.name) == ("polyester_fleece_250gsm", "Polyester fleece, 250 g/m²")
    assert (page.drape.gsm, page.drape.bending_length_cm, page.look.relief) == (250, 3.0, "micro_knit_face")
    assert "shear_n_per_m" in page.drape.general and fleece.drape is None  # a card has no page fields
    assert not hasattr(fleece, "makers") or fleece.makers is None
    rib = bw.fabrics.get("rib_1x1")
    assert rib.drape is None and rib.look.relief == "rib"
    assert not next(f for f in fabrics if f.kind == "rib").buildable
    with pytest.raises(Refused, match="fabric not found"):
        bw.fabrics.get("no_such_fabric")


def test_a_fabric_of_your_own_is_made_from_the_librarys_and_a_build_is_made_in_it(bw: Client, tmp_path: Path) -> None:
    navy = bw.fabrics.make("poly_fleece_250", "Navy fleece", colour="#1F2A44", roughness=0.6)
    assert navy.own and navy.id.startswith("own-") and navy.swatch is None
    assert (navy.based_on.id, navy.colour.hex, navy.own_look) == ("poly_fleece_250", "#1f2a44", {"roughness": 0.6})
    assert [f.id for f in bw.fabrics.yours()] == [navy.id] and bw.fabrics.get(navy.id).name == "Navy fleece"
    assert bw.builds.fabrics()[0] == navy.id
    with pytest.raises(Refused, match="another name"):
        bw.fabrics.make("poly_fleece_250", "navy FLEECE")
    with pytest.raises(Refused, match="a garment can be built in"):
        bw.fabrics.make("rib_1x1", "Rib")

    pattern = tmp_path / "tee_M.dxf"
    pattern.write_bytes(b"0\nEOF\n")
    build = bw.builds.request("A boxy tee, printed direct to garment", sizes=["M"], cap=10, pattern=pattern,
                              fabric=navy.id)  # fmt: skip
    assert (build.fabric, build.fabric_name, build.colour.hex) == (navy.id, "Navy fleece", "#1f2a44")
