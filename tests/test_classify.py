from manyartists.constants import EXPECTED
from manyartists.matrix import cell_id, classify_loss_mode


def test_agree_exact_list():
    assert classify_loss_mode(EXPECTED["artist"], ["Alpha Artist", "Beta Artist"]) == "agree"


def test_first_only():
    assert classify_loss_mode(EXPECTED["artist"], ["Alpha Artist"]) == "first_only"


def test_last_only():
    assert classify_loss_mode(EXPECTED["artist"], ["Beta Artist"]) == "last_only"


def test_empty():
    assert classify_loss_mode(EXPECTED["genre"], []) == "empty"


def test_joined_slash_and_semicolon_and_pipe():
    expect = EXPECTED["artist"]
    assert classify_loss_mode(expect, ["Alpha Artist/Beta Artist"]) == "joined"
    assert classify_loss_mode(expect, ["Alpha Artist;Beta Artist"]) == "joined"
    assert classify_loss_mode(expect, ["Alpha Artist|Beta Artist"]) == "joined"
    assert classify_loss_mode(expect, ["Alpha ArtistBeta Artist"]) == "joined"


def test_reordered_not_agree():
    expect = EXPECTED["genre"]
    assert classify_loss_mode(expect, ["Jazz", "Rock"]) == "reordered"
    assert classify_loss_mode(expect, ["JazzRock"]) == "reordered"


def test_partial_and_extra():
    expect = EXPECTED["artist"]
    assert classify_loss_mode(expect, ["Alpha Artist", "Gamma"]) == "partial"
    assert classify_loss_mode(expect, ["Alpha Artist", "Beta Artist", "Gamma"]) == "extra_values"


def test_other():
    assert classify_loss_mode(EXPECTED["artist"], ["Nothing"]) == "other"


def test_cell_id_shape():
    cid = cell_id("mutagen-mp3-v24", "mp3", "artist", "ffprobe")
    assert cid == "mutagen-mp3-v24--mp3--artist--ffprobe"
    assert len(cid.split("--")) == 4
