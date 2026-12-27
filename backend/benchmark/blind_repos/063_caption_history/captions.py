from dataclasses import dataclass, replace


@dataclass
class Cue:
    start: int
    end: int
    text: str

    def __post_init__(self):
        if self.start < 0 or self.end <= self.start:
            raise ValueError("invalid cue interval")


class Track:
    def __init__(self, cues=()):
        self.cues = [replace(cue) for cue in cues]

    def append(self, start, end, text):
        if self.cues and start < self.cues[-1].end:
            raise ValueError("overlapping cue")
        self.cues.append(Cue(start, end, text))

    def revise(self, index, text):
        self.cues[index].text = text

    def shift(self, milliseconds):
        if any(cue.start + milliseconds < 0 for cue in self.cues):
            raise ValueError("shift before beginning")
        for cue in self.cues:
            cue.start += milliseconds
            cue.end += milliseconds
