import pytest

from notifications import NotificationSettings


@pytest.fixture
def settings():
    prefs = NotificationSettings()
    prefs.import_profile({
        "email": True,
        "footer": "Team bulletin",
        "digest": {"language": "it", "enabled": False, "hour": 16},
    })
    return prefs


def test_email_can_be_switched_off(settings):
    settings.edit({"email": False})
    assert settings.export()["email"] is False


def test_midnight_keeps_other_digest_choices(settings):
    settings.edit({"digest": {"hour": 0}})
    assert settings.export()["digest"] == {"language": "it", "enabled": False, "hour": 0}


def test_clear_footer(settings):
    settings.edit({"footer": None})
    assert settings.export()["footer"] is None


def test_full_import_resets_to_default_schedule(settings):
    settings.import_profile({"digest": {"hour": 7}})
    assert settings.export() == {
        "email": True,
        "footer": None,
        "digest": {"language": "en", "enabled": True, "hour": 7},
    }


def test_import_accepts_explicit_switches(settings):
    settings.import_profile({"email": False, "digest": {"hour": 0, "enabled": False}})
    assert settings.export()["email"] is False
    assert settings.export()["digest"]["hour"] == 0
    assert settings.export()["digest"]["enabled"] is False


def test_empty_edit_keeps_preferences(settings):
    before = settings.export()
    settings.edit({})
    assert settings.export() == before


def test_edit_does_not_mutate_request(settings):
    payload = {"digest": {"hour": 21}}
    settings.edit(payload)
    assert payload == {"digest": {"hour": 21}}


def test_invalid_edit_is_atomic(settings):
    before = settings.export()
    with pytest.raises(ValueError):
        settings.edit({"footer": "Later", "digest": {"hour": 24}})
    assert settings.export() == before


def test_export_is_detached(settings):
    copy = settings.export()
    copy["digest"]["language"] = "ja"
    assert settings.export()["digest"]["language"] == "it"
