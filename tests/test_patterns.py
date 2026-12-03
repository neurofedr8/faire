import pytest

from faire.state import inside, match

FILE = "sourcedata/beh/a_x/sub-01/ses-01/sub-01_ses-01_task-quiz_beh.tsv"


@pytest.mark.parametrize("pattern, expected", [
    ("sourcedata/beh/*/sub-01/ses-01/*_beh.tsv", True),
    ("sourcedata/beh/*/sub-01/ses-01", True),   # a directory matches the files under it
    ("sourcedata/beh/*/sub-01/ses-01/", True),  # trailing slash ignored
    ("sourcedata/**/*_beh.tsv", True),
    ("sourcedata/beh/*/sub-02", False),
    ("sourcedata/*/sub-01", False),             # `*` stays within a segment
])
def test_match(pattern, expected):
    assert match(pattern, FILE) is expected


def test_inside_ignores_trailing_slash():
    assert inside("sourcedata/beh/*/sub-01/ses-01/", "sourcedata/beh/a_x") == "sub-01/ses-01"
