from collections import Counter
from random import Random

from photo_gallery import Gallery


def test_edit_history_matches_index_rebuilt_from_the_last_revision():
    rng = Random(91)
    gallery, model = Gallery(), {}
    tags = ["fog", "pink", "street", "red"]
    for _ in range(120):
        key = str(rng.randrange(6))
        if key in model and rng.randrange(5) == 0:
            gallery.withdraw(key)
            del model[key]
        else:
            labels = rng.choices(tags, k=rng.randrange(6))
            model[key] = set(labels)
            gallery.publish(key, key, (label.upper() for label in labels))
        assert gallery.sidebar() == Counter(t for items in model.values() for t in items)
        for tag in tags:
            assert [p.photo_id for p in gallery.search(tag)] == sorted(
                photo for photo, current in model.items() if tag in current
            )
