from dataclasses import dataclass

from stock import Size


@dataclass(frozen=True)
class Layout:
    across: int
    down: int
    rotated: bool

    @property
    def count(self):
        return self.across * self.down


def fit_axis(available, length, spacing):
    return available // (length + spacing)


def arrange(sheet: Size, label: Size, *, margin=0, spacing=0, rotate=False):
    if spacing < 0:
        raise ValueError("negative spacing")
    page = sheet.inset(margin)
    options = [(label, False)]
    if rotate:
        options.append((label.rotated(), True))

    layouts = []
    for size, rotated in options:
        columns = fit_axis(page.width, size.width, spacing)
        rows = fit_axis(page.height, size.height, spacing)
        layouts.append(Layout(columns, rows, rotated))
    return max(layouts, key=lambda layout: layout.count)
