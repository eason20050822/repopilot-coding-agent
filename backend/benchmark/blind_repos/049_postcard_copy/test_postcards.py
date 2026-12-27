from postcards import Postcard


def test_customer_message_is_literal():
    card = Postcard("From [[city]]", "[[message]]")
    assert card.proof("Ari", "Meet me at [[city]]", "Bath") == (
        "From Bath", "Meet me at [[city]]"
    )


def test_repeat_recipient():
    card = Postcard("[[recipient]]", "Dear [[recipient]], hello [[recipient]]!")
    assert card.proof("Ola", "", "Ely") == ("Ola", "Dear Ola, hello Ola!")


def test_leave_editor_marks_in_place():
    card = Postcard("[[author]]", "[[City]] and [[city]]")
    assert card.proof("Bo", "", "York") == ("[[author]]", "[[City]] and York")


def test_edition_number():
    card = Postcard("#[[edition]]", "[[city]][[edition]]")
    assert card.proof("Bo", "", "York", 7) == ("#7", "York7")


def test_backslashes_and_currency():
    card = Postcard("Offer", "[[message]]")
    assert card.proof("A", r"$10 \1", "Lima")[1] == r"$10 \1"


def test_empty_message_erases_the_field():
    assert Postcard("Hi", "([[message]])").proof("A", "", "Lima")[1] == "()"
