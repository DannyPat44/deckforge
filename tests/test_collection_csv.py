"""
collection_import_csv.

REGRESSION ff426bc: a real 1,693-row Moxfield export was hand-transcribed
into the csv_text argument and silently arrived 3 rows short. Nothing failed;
the import just reported success on a collection missing three cards, which
then quietly under-reported what had to be bought. The fix was to read the
file from disk (csv_path), strip the UTF-8 BOM Moxfield exports carry, and
return rows_parsed so the count can be checked against the source file.

The CSVs here are generated rather than committed: the real export is the
user's own collection, and the properties that matter -- row count, quoted
names containing commas, "Front // Back" names, a BOM, blank lines, repeated
printings of one card -- are structural, not personal.
"""

import csv
import io

import pytest

HEADER = "Count,Name,Edition,Foil,Condition\n"


def write_csv(tmp_path, rows, *, bom=False, name="collection.csv", header=HEADER):
    """Writes a Moxfield-shaped export and returns its path."""
    buf = io.StringIO()
    buf.write(header)
    writer = csv.writer(buf, lineterminator="\n")
    for row in rows:
        writer.writerow(row)
    text = buf.getvalue()
    path = tmp_path / name
    path.write_text(("﻿" if bom else "") + text, encoding="utf-8")
    return path


def big_collection(n=1693):
    """n distinct rows, with the awkward shapes a real export contains."""
    rows = [
        [1, "Aang, at the Crossroads // Aang, Destined Savior", "tla", "", "nearMint"],
        [4, "Aang's Journey", "tla", "", "nearMint"],
        [2, "Treasure Map // Treasure Cove", "xln", "foil", "nearMint"],
        [1, "Jace, the Mind Sculptor", "wwk", "", "lightlyPlayed"],
    ]
    rows += [[1, f"Filler Card {i}", "neo", "", "nearMint"] for i in range(n - len(rows))]
    assert len(rows) == n
    return rows


# ==========================================================================
# The regression: every row lands
# ==========================================================================
def test_csv_path_imports_every_one_of_1693_rows(server, tmp_path):
    """REGRESSION ff426bc: the transcribed import arrived 3 rows short."""
    path = write_csv(tmp_path, big_collection(1693))
    result = server.collection_import_csv(csv_path=str(path), collection_name="mine")

    assert result["rows_parsed"] == 1693
    assert result["unique_cards"] == 1693
    assert result["total_copies"] == 1693 + 3 + 1  # the 4-of and the 2-of

    source_rows = len(path.read_text().splitlines()) - 1
    assert result["rows_parsed"] == source_rows, "rows_parsed must match the file"


def test_rows_parsed_is_reported_so_a_short_import_is_visible(server, tmp_path):
    path = write_csv(tmp_path, big_collection(1690))
    assert server.collection_import_csv(csv_path=str(path), collection_name="m")["rows_parsed"] == 1690


def test_bom_does_not_default_every_quantity_to_one(server, tmp_path):
    """A BOM turns the "Count" header into "\\ufeffCount".

    Left in place, every row's Count reads as missing and defaults to 1 --
    an import that looks entirely successful and undercounts a 4-of by three.
    """
    rows = [[4, "Lightning Bolt", "m11", "", "nearMint"], [3, "Ponder", "lrw", "", "nearMint"]]
    path = write_csv(tmp_path, rows, bom=True)
    result = server.collection_import_csv(csv_path=str(path), collection_name="m")

    assert result["total_copies"] == 7, "the BOM defaulted quantities to 1"
    assert result["rows_parsed"] == 2
    assert {e["name"]: e["qty"] for e in server.collection_get("m")} == {
        "Lightning Bolt": 4,
        "Ponder": 3,
    }


def test_inline_csv_text_also_strips_a_bom(server):
    result = server.collection_import_csv(
        csv_text="﻿" + HEADER + "4,Lightning Bolt,m11,,nearMint\n",
        collection_name="m",
    )
    assert result["total_copies"] == 4


def test_quantities_sum_across_printings_of_one_card(server, tmp_path):
    rows = [
        [2, "Lightning Bolt", "m11", "", "nearMint"],
        [1, "Lightning Bolt", "sta", "foil", "lightlyPlayed"],
        [4, "Lightning Bolt", "2xm", "", "nearMint"],
    ]
    path = write_csv(tmp_path, rows)
    result = server.collection_import_csv(csv_path=str(path), collection_name="m")

    assert result["rows_parsed"] == 3
    assert result["unique_cards"] == 1
    assert result["total_copies"] == 7
    (entry,) = server.collection_get("m")
    assert entry["qty"] == 7
    assert [p["set"] for p in entry["printings"]] == ["m11", "sta", "2xm"]
    assert [p["qty"] for p in entry["printings"]] == [2, 1, 4]
    assert [p["foil"] for p in entry["printings"]] == [False, True, False]


def test_split_cards_are_stored_under_their_front_face(server, tmp_path):
    """purchase_list matches on the front face, so the collection must too."""
    path = write_csv(tmp_path, [[1, "Treasure Map // Treasure Cove", "xln", "", "nearMint"]])
    server.collection_import_csv(csv_path=str(path), collection_name="m")
    assert server.collection_get("m")[0]["name"] == "Treasure Map"


def test_blank_rows_are_skipped_without_being_counted(server, tmp_path):
    path = tmp_path / "c.csv"
    path.write_text(HEADER + "4,Lightning Bolt,m11,,nearMint\n\n   \n1,Ponder,lrw,,nearMint\n")
    result = server.collection_import_csv(csv_path=str(path), collection_name="m")
    assert result["rows_parsed"] == 2
    assert result["unique_cards"] == 2


def test_rows_with_no_name_are_skipped(server, tmp_path):
    path = write_csv(tmp_path, [[4, "", "m11", "", ""], [1, "Ponder", "lrw", "", ""]])
    assert server.collection_import_csv(csv_path=str(path), collection_name="m")["rows_parsed"] == 1


def test_unparseable_count_falls_back_to_one(server, tmp_path):
    path = write_csv(tmp_path, [["many", "Ponder", "lrw", "", ""]])
    assert server.collection_import_csv(csv_path=str(path), collection_name="m")["total_copies"] == 1


def test_names_containing_commas_survive_quoting(server, tmp_path):
    path = write_csv(tmp_path, [[1, "Jace, the Mind Sculptor", "wwk", "", ""]])
    server.collection_import_csv(csv_path=str(path), collection_name="m")
    assert server.collection_get("m")[0]["name"] == "Jace, the Mind Sculptor"


# ==========================================================================
# Argument handling
# ==========================================================================
def test_neither_argument_is_an_error_naming_both(server):
    with pytest.raises(ValueError) as excinfo:
        server.collection_import_csv()
    assert "csv_path" in str(excinfo.value) and "csv_text" in str(excinfo.value)


def test_both_arguments_is_an_error(server, tmp_path):
    path = write_csv(tmp_path, [[1, "Ponder", "lrw", "", ""]])
    with pytest.raises(ValueError):
        server.collection_import_csv(csv_text=HEADER, csv_path=str(path))


def test_missing_file_names_the_resolved_path(server, tmp_path):
    with pytest.raises(ValueError) as excinfo:
        server.collection_import_csv(csv_path=str(tmp_path / "nope.csv"))
    assert "nope.csv" in str(excinfo.value)


def test_a_directory_is_rejected(server, tmp_path):
    with pytest.raises(ValueError) as excinfo:
        server.collection_import_csv(csv_path=str(tmp_path))
    assert "not a file" in str(excinfo.value)


def test_tilde_in_the_path_is_expanded(server, tmp_path, monkeypatch, store):
    """~ must resolve -- the docstring tells callers to pass ~/Downloads/....

    HOME is already the suite's throwaway directory, so this writes there.
    """
    target = store.DATA_DIR / "export.csv"
    target.write_text(HEADER + "4,Lightning Bolt,m11,,nearMint\n")
    result = server.collection_import_csv(csv_path="~/.deckforge/export.csv",
                                          collection_name="m")
    assert result["total_copies"] == 4


# ==========================================================================
# Storage side
# ==========================================================================
def test_import_replaces_a_collection_of_the_same_name(server, tmp_path):
    server.collection_import_csv(csv_path=str(write_csv(tmp_path, [[4, "Ponder", "lrw", "", ""]],
                                                        name="a.csv")),
                                 collection_name="m")
    server.collection_import_csv(csv_path=str(write_csv(tmp_path, [[1, "Brainstorm", "ice", "", ""]],
                                                        name="b.csv")),
                                 collection_name="m")
    assert [e["name"] for e in server.collection_get("m")] == ["Brainstorm"]


def test_a_named_collection_does_not_touch_the_default_one(server, tmp_path):
    path = write_csv(tmp_path, [[1, "Ponder", "lrw", "", ""]])
    server.collection_import_csv(csv_path=str(path), collection_name="friend_alex")
    assert server.collection_get() == []
    assert server.collection_get("friend_alex")[0]["name"] == "Ponder"


def test_collection_list_and_delete(server, tmp_path):
    path = write_csv(tmp_path, [[4, "Ponder", "lrw", "", ""], [1, "Brainstorm", "ice", "", ""]])
    server.collection_import_csv(csv_path=str(path), collection_name="friend_alex")
    assert server.collection_list() == [
        {"collection": "friend_alex", "unique_cards": 2, "total_copies": 5}
    ]
    assert server.collection_delete("friend_alex") == {"deleted": "friend_alex"}
    assert server.collection_list() == []
    assert "error" in server.collection_delete("friend_alex")


def test_collection_get_of_an_unknown_name_is_empty_not_an_error(server):
    assert server.collection_get("never_imported") == []


def test_the_collector_number_is_kept(server, tmp_path):
    path = write_csv(tmp_path, [["1", "Spirit", "tmh3", "", "NM", "4"]],
                     header="Count,Name,Edition,Foil,Condition,Collector Number\n")
    server.collection_import_csv(csv_path=str(path), collection_name="default")
    assert server._load_collection("default")[0]["printings"][0]["cn"] == "4"
