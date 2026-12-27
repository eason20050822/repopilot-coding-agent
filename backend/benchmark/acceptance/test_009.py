from release_archive import ReleaseArchive
from release_draft import Draft


def test_reordering_and_replacing_draft_lines_preserves_published_sections():
    archive = ReleaseArchive()
    draft = Draft({"Tools": ["Build", "Test"], "API": ["Search"]})
    draft.publish_to(archive, "stable")
    draft.sections["Tools"].reverse()
    draft.sections["API"][0] = "Export"
    draft.publish_to(archive, "next")
    assert archive.render("stable") == "## Tools\n- Build\n- Test\n## API\n- Search"
    assert archive.render("next") == "## Tools\n- Test\n- Build\n## API\n- Export"
