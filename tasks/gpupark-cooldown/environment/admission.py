def choose(waiting, free):
    if waiting and waiting[0][1] <= free:
        return waiting[0]


def expired(waiting, now):
    return [job for job in waiting if job[3] < now]
