"""Group creation under a token that only sees its own group (offline)."""

from types import SimpleNamespace

import pytest
from gitlab import exceptions as gle

from faire.platform import PlatformError
from faire.platform.gitlab import GitLabPlatform


class Groups:
    """Fake `gl.groups`: `visible` paths resolve, others 404; `taken` paths exist unseen."""

    def __init__(self, visible, taken=()):
        self.groups = {p: SimpleNamespace(id=i, full_path=p) for i, p in enumerate(visible)}
        self.taken, self.created = set(taken), []

    def get(self, path):
        if path not in self.groups:
            raise gle.GitlabGetError("404 Group Not Found", response_code=404)
        return self.groups[path]

    def create(self, payload):
        parent = next((g for g in self.groups.values() if g.id == payload.get("parent_id")), None)
        path = f"{parent.full_path}/{payload['path']}" if parent else payload["path"]
        if path in self.taken or path in self.groups:
            raise gle.GitlabCreateError(
                'Failed to save group {:path=>["has already been taken"]}', response_code=400)
        self.created.append(path)
        self.groups[path] = SimpleNamespace(id=len(self.groups) + 100, full_path=path)
        return self.groups[path]


def platform(groups):
    gl = GitLabPlatform("https://gitlab.example.org", "token", "lab/studyx")
    gl.gl = SimpleNamespace(groups=groups)
    return gl


def test_existing_root_group_with_hidden_parent():
    groups = Groups(visible=["lab/studyx"], taken=["lab"])
    group = platform(groups)._ensure_group("lab/studyx/sourcedata/dicoms")
    assert group.full_path == "lab/studyx/sourcedata/dicoms"
    assert groups.created == ["lab/studyx/sourcedata", "lab/studyx/sourcedata/dicoms"]


def test_existing_group_creates_nothing():
    groups = Groups(visible=["lab", "lab/studyx"])
    assert platform(groups)._ensure_group("lab/studyx").full_path == "lab/studyx"
    assert groups.created == []


def test_invisible_root_group_explains():
    groups = Groups(visible=[], taken=["lab", "lab/studyx"])
    with pytest.raises(PlatformError, match="'lab/studyx' does not exist or this token"):
        platform(groups)._ensure_group("lab/studyx/sourcedata/dicoms")
    assert groups.created == []


def test_hidden_subgroup_explains():
    groups = Groups(visible=["lab/studyx"], taken=["lab/studyx/sourcedata"])
    with pytest.raises(PlatformError, match="'lab/studyx/sourcedata' does not exist or this token"):
        platform(groups)._ensure_group("lab/studyx/sourcedata/dicoms")
