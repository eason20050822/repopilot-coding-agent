from retry_settings import parse_policy


def schedule_retries(payload: str, failed_at: int) -> list[int]:
    policy = parse_policy(payload)
    next_attempt = failed_at
    delay = policy.start_delay
    targets = []
    for _ in range(policy.retries):
        next_attempt += delay
        targets.append(next_attempt)
        delay = min(60, delay * 2)
    return targets
