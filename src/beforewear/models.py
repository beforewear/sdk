"""The protocol's resources as typed models (docs/PROTOCOL.md).

They read what the server answers. A field the server adds later is kept on the model's ``extra``, never refused, so
an SDK of today reads a server of tomorrow.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Answer(BaseModel):
    model_config = ConfigDict(extra="allow")


class Size(_Answer):
    """A size of a garment, as built: when it was finished and the models it is shown on."""

    size: str
    final_at: str | None = None
    on_model: list[str] = Field(default_factory=list)
    run: str | None = None
    check: dict | None = None
    fit: dict | None = None
    states: list = Field(default_factory=list)


class Garment(_Answer):
    """A built garment in the library. Its id is its key (``vb-py-aop-hood``)."""

    id: str
    name: str
    sku: str | None = None
    technique: Literal["aop", "dtg"] | str | None = None
    kind: str | None = None
    anatomy: str | None = None
    fabric: str | None = None
    fabric_name: str | None = None
    """Its fabric as a person reads it: "Polyester fleece, smooth face"."""
    fabric_page: str | None = None
    """The id ``fabrics.get`` takes for its fabric ('' where it has none on record)."""
    sizes: list[Size] = Field(default_factory=list)
    url: str | None = None


class Sewn(_Answer):
    """The profile the engine sews a fabric in, by id and by name; None where it is not sewn yet."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    profile: str | None = Field(default=None, alias="in")
    name: str = Field(default="", alias="in_name")


class Drape(_Answer):
    """How a fabric drapes: its physics. A garment changed to another fabric is sewn again.

    ``general`` names the numbers that are the engine's setting for most knits, not a reading of this fabric.
    """

    gsm: float | None = None
    bending_length_cm: float | None = None
    """How far a strip of it overhangs before it bends (the cantilever test): longer is stiffer."""
    thickness_mm: float | None = None
    stretch_n_per_m: float | None = None
    shear_n_per_m: float | None = None
    general: list[str] = Field(default_factory=list)


class Look(_Answer):
    """How a fabric's face looks: its texture at real size and its finish. A garment's colour goes over it."""

    relief: str | None = None
    """The face's knit or weave as its texture draws it: jersey, brushed, micro_knit_face, mesh, rib, woven."""
    relief_mm: dict[str, float] = Field(default_factory=dict)
    tile_mm: float | None = None
    """The texture's repeat on the cloth."""
    heather_tile_mm: float | None = None
    roughness: float | None = None
    sheen: float | None = None


class BasedOn(_Answer):
    """The library fabric one of yours is made from, and sewn and draped as."""

    id: str
    name: str


class Fabric(_Answer):
    """A fabric of the library, or one of your own: what it is made of, its swatch, and whether a build may be in it.
    Its id is what ``builds.request(fabric=...)`` takes.

    One of your own (``fabrics.make``; ``own`` True, its id ``own-`` and ten hex digits) is made from a library
    fabric (``based_on``) and sewn and draped as it is, in your name, ``colour`` and look (``own_look``: ``texture``,
    ``roughness``, ``sheen``). It has no swatch link: Studio keeps the picture it drew of it.

    ``fabrics.list`` gives each one's card, ``garments`` the count of the garments you see made in it; ``fabrics.get``
    gives its page as well (``structure``, ``yarn``, ``finish``, ``sewn``, ``drape``, ``look``), ``garments`` their ids.
    A fabric is named for what it is, never for who makes it. A garment sewn in a
    profile no fabric is on record for has the profile's page: ``profile`` True, no swatch, and ``fabrics`` the
    library's sewn as it.
    """

    id: str
    name: str
    words: str = ""
    kind: str | None = None
    kind_name: str | None = None
    fibres: list[tuple[str, float]] = Field(default_factory=list)
    gsm: float | None = None
    heather: bool = False
    buildable: bool = False
    swatch: dict[str, str] | None = None
    """Links to its picture, a 40 cm square of it fallen over a stand, undyed, by width in px ("384", "768"). They open
    in a browser signed in to Studio: a fabric is never shown on a public website."""
    garments: int | list[str] | None = None
    profile: bool = False
    structure: str | None = None
    yarn: str | None = None
    finish: list[str] = Field(default_factory=list)
    sewn: Sewn | None = None
    drape: Drape | None = None
    """None for a rib: it drapes with the garment it is knitted into."""
    look: Look | None = None
    fabrics: list[Fabric] = Field(default_factory=list)
    url: str | None = None
    own: bool = False
    based_on: BasedOn | None = None
    colour: Colour | None = None
    """Your fabric's colour; None where it is undyed."""
    own_look: dict[str, float] | None = None


class Area(_Answer):
    """Where a garment takes print, named as a person reads it, with its size in cm."""

    area: str
    width_cm: float
    height_cm: float


class Layer(_Answer):
    """One thing on a design, in the order they print."""

    id: str
    kind: Literal["print", "artwork", "motif", "lettering", "generated"]
    name: str | None = None
    hidden: bool = False
    area: str | None = None
    width_cm: float | None = None
    x: float | None = None
    y: float | None = None
    rotate: bool | None = None
    colour: str | None = None
    text: str | None = None
    preset_id: str | None = None
    artwork_id: str | None = None
    repeat_cm: float | None = None
    areas: list[str] = Field(default_factory=list)


class OwnColour(_Answer):
    """A rib piece's own colour on a design: #rrggbb and its name."""

    colour: str
    name: str | None = None


class Design(_Answer):
    """A design on one garment at one size. Studio opens it as it is (``url``)."""

    id: str
    name: str
    garment: str
    garment_name: str | None = None
    technique: str | None = None
    size: str
    say: str = ""
    revision: int = 1
    url: str | None = None
    base_colour: str | None = None
    base_colour_name: str | None = None
    # the rib in a colour of its own, on a garment dyed to order, by piece: {piece: OwnColour}
    pieces: dict[str, OwnColour] = Field(default_factory=dict)
    layers: list[Layer] = Field(default_factory=list)
    areas: list[Area] = Field(default_factory=list)
    note: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class Preset(_Answer):
    """A ready-made look: a pattern or a motif goes on as it is; a mural or an abstract is words to generate from."""

    id: str
    kind: Literal["pattern", "motif", "mural", "abstract"] | str
    name: str
    words: str = ""
    repeat_cm: float | None = None
    width_cm: float | None = None
    background: str | None = None


class Picture(_Answer):
    """One picture of a mockup, saved to disk."""

    model: str
    view: str
    path: str


class Mockup(_Answer):
    """The garment's own models wearing a design."""

    design_id: str
    kind: str = "on_model"
    pictures: list[Picture] = Field(default_factory=list)


class PieceFile(_Answer):
    """One piece's print file in the ZIP."""

    file: str
    piece: str
    width_cm: float
    height_cm: float
    width_px: int
    height_px: int


class PrintFiles(_Answer):
    """A design's print files: the ZIP saved to disk, what is in it, and its README."""

    path: str
    files: list[PieceFile] = Field(default_factory=list)
    readme: str = ""


class Generation(_Answer):
    """A run of the design generator; ``design`` once it is drawn."""

    handle: str
    status: Literal["pending", "running", "complete", "failed"] | str
    done: bool = False
    progress: float | None = None
    stage: str = ""
    error: str | None = None
    design: Design | None = None


class Entry(_Answer):
    """One change to the balance."""

    kind: str
    what: str
    amount_cents: int
    balance_after_cents: int
    created_at: str | None = None


class Balance(_Answer):
    """The organization's dollars."""

    balance_cents: int
    currency: str = "usd"
    top_ups_open: bool | None = None
    recent: list[Entry] = Field(default_factory=list)
    url: str | None = None


class SentFile(_Answer):
    """A file a build was given, as the server kept it."""

    name: str
    bytes: int


class Status(_Answer):
    """Where a garment of yours stands: building, needs (you), review, approved, or ended."""

    kind: str
    words: str = ""


class Stage(_Answer):
    """One size of a build as it goes: where it stands, in plain words, and the step it is at.

    A size refused for a file the person could send names it (``send``), in plain words.
    """

    name: str
    state: str = ""
    said: str = ""
    step: str | None = None
    send: str | None = None


class Line(_Answer):
    """A line a build's computer said, in plain words, and when it came."""

    line: str
    at: str | None = None


class Question(_Answer):
    """What a build asks the person: the sizes it holds, what it rests on, and answers to pick from, where few."""

    question: str
    detail: str = ""
    answers: list[str] = Field(default_factory=list)
    sizes: list[str] = Field(default_factory=list)


class Price(_Answer):
    """What a build of some sizes comes to, about, and how long it takes; the cap it stops at unless told."""

    sizes: list[str]
    about_cents: int
    about_seconds: int
    said: str = ""
    cap_dollars: int
    balance_cents: int


class Colour(_Answer):
    """A colour by its name and #rrggbb."""

    name: str
    hex: str


class ToSend(_Answer):
    """The sizes an ended build refused for a file the person could send; what a build of them comes to, about."""

    sizes: list[str]
    cents: int
    seconds: int
    cap_cents: int


class Build(_Answer):
    """A build of your garment: asked for, waiting for its computer, running, asking you, built, or ended."""

    id: str
    garment: str
    name: str
    technique: str | None = None
    start: Literal["pattern", "model"] | str
    sizes: list[str] = Field(default_factory=list)
    fabric: str = ""
    """The fabric's id (``fabrics.get``); a build asked before 2026-11-05 holds the profile it was sewn in."""
    fabric_name: str | None = None
    fabric_page: str | None = None
    colour: Colour | None = None
    """The colour the garment is made in, its fabric dyed; None where none was asked."""
    rib: Colour | None = None
    """Its rib's own colour (collar, cuffs and hem band), where it differs from the garment's."""
    note: str = ""
    computer: str
    computer_name: str | None = None
    cap_cents: int
    files: dict[str, list[SentFile]] = Field(default_factory=dict)
    state: Literal["requested", "running", "asking", "built", "refused", "failed", "stopped", "cancelled"] | str
    said: str = ""
    seconds: int = 0
    charged_cents: int = 0
    held_cents: int = 0
    stages: list[Stage] = Field(default_factory=list)
    feed: list[Line] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)
    to_send: ToSend | None = None
    follows: str | None = None
    followed_by: str | None = None
    status: Status | None = None
    url: str | None = None
    created_at: str | None = None
    started_at: str | None = None
    ended_at: str | None = None
