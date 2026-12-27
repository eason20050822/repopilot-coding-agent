from dataclasses import dataclass

from lettering import fill


@dataclass(frozen=True)
class Postcard:
    front: str
    back: str

    def proof(self, recipient, message, city, edition=1):
        values = {
            "recipient": recipient,
            "message": message,
            "city": city,
            "edition": edition,
        }
        return (fill(self.front, values), fill(self.back, values))
