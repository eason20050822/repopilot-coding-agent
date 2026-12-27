from image_reference import Image, parse_release


class Catalog:
    def __init__(self) -> None:
        self.teams: dict[str, list[Image]] = {}

    def import_release(self, line: str) -> Image:
        team, image = parse_release(line)
        images = self.teams.setdefault(team, [])
        if image not in images:
            images.append(image)
        return image

    def labels(self, team: str) -> list[str]:
        return [image.label() for image in self.teams.get(team, [])]

    def owners(self, image: Image) -> list[str]:
        return sorted(team for team, images in self.teams.items() if image in images)
