from schedule import staffed_intervals


def daily_minutes(shifts, weekday):
    if weekday not in range(7):
        raise ValueError("invalid weekday")
    through = 0
    total = 0
    for start, end in sorted(staffed_intervals(shifts, weekday)):
        total += max(0, end - max(start, through))
        through = max(through, end)
    return total


def weekly_minutes(shifts):
    roster = tuple(shifts)
    return [daily_minutes(roster, weekday) for weekday in range(7)]
