"""Tests for which locations may be read. Each test has a folder it may not leave."""

import os

import pytest

from tablesleuth.services.storage import LocationError, LocationRules


@pytest.fixture
def folder(tmp_path):
    """The allowed folder, next to a secret and to a folder whose name starts the same."""
    for name in ("tables/sales", "tables-private"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "secret.txt").write_text("secret")
    return tmp_path / "tables"


@pytest.fixture
def rules(folder):
    return LocationRules.parse(f"D:/lake={folder};warehouse/dev={folder};{folder}")


@pytest.mark.parametrize(
    "location",
    [
        "D:/lake/sales",
        "D:\\lake\\sales",
        "d:/LAKE/sales/",
        "file:///D:/lake/sales",
        "file:/D:/lake/sales",
        "warehouse/dev/sales",
        "./warehouse/dev/sales",
        "D:/lake/other/../sales",
    ],
)
def test_recorded_paths_lead_to_the_actual_folder(rules, folder, location):
    assert rules.resolve(location) == (folder / "sales").as_posix()


def test_actual_paths_work_with_and_without_a_scheme(rules, folder):
    want = (folder / "sales").as_posix()
    assert rules.resolve(want) == want
    assert rules.resolve(f"file://{'' if want.startswith('/') else '/'}{want}") == want
    assert rules.resolve(f"file://localhost{'' if want.startswith('/') else '/'}{want}") == want


def test_names_that_look_encoded_are_left_alone(rules, folder):
    # Spark writes a partition value "a/b" as a folder that is really called "x=a%2Fb".
    assert rules.resolve("D:/lake/x=a%2Fb") == (folder / "x=a%2Fb").as_posix()


@pytest.mark.parametrize(
    "location",
    [
        "",
        "/etc/passwd",
        "C:/Windows/win.ini",
        "secret.txt",
        "D:/lake/../secret.txt",
        "D:/lake/sales/../../secret.txt",
        "D:/lake-private/x",
        "D:/lakes",
        "warehouse/dev/../../secret.txt",
        "Warehouse/dev/sales",
        "file:///etc/passwd",
        "file://server/share/x",
        "//server/share/x",
        "\\\\server\\share\\x",
        "\\\\?\\C:\\Windows\\win.ini",
        "http://169.254.169.254/latest/meta-data",
        "gs://bucket/x",
        "s3:///no-bucket",
        "s3://localhost:8193/x",
        "s3://evil.example#/x",
        "s3://evil.example?x/y",
        "s3://user@evil.example/x",
        "s3://evil.example\\x/y",
        "s3://../x",
        "s3://a b/x",
        "D:/lake/sales\x00.txt",
        "D:/lake/sales\n",
    ],
)
def test_everything_else_is_refused(rules, location):
    with pytest.raises(LocationError) as error:
        rules.resolve(location)
    assert "lake" not in str(error.value)


def test_a_folder_whose_name_starts_the_same_is_refused(rules, folder):
    with pytest.raises(LocationError):
        rules.resolve(f"{folder.as_posix()}-private/x")


def test_a_link_out_of_the_folder_is_refused(rules, folder):
    try:
        os.symlink(folder.parent, folder / "link", target_is_directory=True)
    except OSError:
        pytest.skip("Windows needs extra rights to create links")
    with pytest.raises(LocationError):
        rules.resolve("D:/lake/link/secret.txt")


@pytest.mark.parametrize("scheme", ["s3", "s3a", "s3n", "S3"])
def test_s3_addresses_are_passed_on(rules, scheme):
    assert rules.resolve(f"{scheme}://bucket/a%20b/../c") == "s3://bucket/a%20b/../c"


def test_the_inner_folder_wins(tmp_path):
    rules = LocationRules.parse(f"/lake={tmp_path / 'a'}; /lake/new={tmp_path / 'b'};")
    assert rules.resolve("/lake/new/x") == (tmp_path / "b/x").resolve().as_posix()
    assert rules.resolve("/lake/newer/x") == (tmp_path / "a/newer/x").resolve().as_posix()


def test_nothing_local_is_allowed_by_default():
    with pytest.raises(LocationError):
        LocationRules.parse("").resolve("/tables/x")


@pytest.mark.parametrize("text", ["D:/lake=", "/", "D:/lake=/"])
def test_unsafe_settings_are_refused(text):
    with pytest.raises(ValueError, match="LOCAL_FOLDERS"):
        LocationRules.parse(text)
