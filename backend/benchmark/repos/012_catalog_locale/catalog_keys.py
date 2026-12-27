from dataclasses import dataclass


@dataclass(frozen=True)
class Selection:
    shop: str
    department: str
    locale: str

    @classmethod
    def parse(cls, shop: str, department: str, locale: str):
        language = locale.strip().lower().replace("_", "-")
        if not shop or not department or not language:
            raise ValueError("Incomplete catalog selection")
        return cls(shop, department, language)

    def cache_key(self) -> tuple[str, ...]:
        return (self.shop, self.department)
