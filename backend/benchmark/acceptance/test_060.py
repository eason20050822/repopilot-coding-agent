from notifications import NotificationSettings


def test_multiple_partial_edits_and_a_fresh_import():
    settings = NotificationSettings()
    settings.import_profile({"footer": "Draft", "digest": {"hour": 17, "language": "ko"}})
    settings.edit({"email": False, "digest": {"enabled": False}})
    settings.edit({"footer": None, "digest": {"hour": 0}})
    assert settings.export() == {
        "email": False,
        "footer": None,
        "digest": {"hour": 0, "language": "ko", "enabled": False},
    }
    settings.import_profile({"footer": "Tomorrow"})
    assert settings.export() == {
        "email": True,
        "footer": "Tomorrow",
        "digest": {"hour": 9, "language": "en", "enabled": True},
    }


def test_language_only_edit_after_midnight_setup():
    settings = NotificationSettings()
    settings.import_profile({"digest": {"hour": 0, "enabled": False}})
    settings.edit({"digest": {"language": "es"}})
    assert settings.export()["digest"] == {"language": "es", "hour": 0, "enabled": False}
