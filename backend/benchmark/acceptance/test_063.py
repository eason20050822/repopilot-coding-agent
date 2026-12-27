from captions import Cue, Track
from history import Checkpoints


def test_reopened_cut_can_branch_and_keep_changing():
    history = Checkpoints()
    initial = Track([Cue(10, 30, "A"), Cue(40, 60, "B")])
    history.save("base", initial)
    cut = history.open("base")
    cut.revise(1, "C")
    history.save("branch", cut)
    cut.shift(-10)
    cut.revise(0, "a")
    cut.append(50, 70, "D")
    assert history.open("base").cues == [Cue(10, 30, "A"), Cue(40, 60, "B")]
    assert history.open("branch").cues == [Cue(10, 30, "A"), Cue(40, 60, "C")]
    assert cut.cues == [Cue(0, 20, "a"), Cue(30, 50, "C"), Cue(50, 70, "D")]
