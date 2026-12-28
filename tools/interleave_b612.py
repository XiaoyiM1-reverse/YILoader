"""Exhaustive small protocol model, NOT a camera or timing simulator."""
from collections import deque

# 0 unseen, 1 accepted before queue, 2 queued, 3 file active,
# 4 pending completion callback, 5 completed or declined before acceptance.
def check(covered):
    start = (0, 0, 0)
    todo = deque([(start, ())])
    seen = {start}
    unsafe = committed = 0
    first = None
    while todo:
        state, trace = todo.popleft()
        photo, view, phase = state
        jobs = (photo, view)
        if phase == 2:
            committed += 1
            if any(0 < x < 5 for x in jobs):
                unsafe += 1
                if first is None: first = trace
            continue
        def add(s, action):
            if s not in seen:
                seen.add(s)
                todo.append((s, trace + (action,)))
        if not phase:
            add((*jobs, 1), 'freeze')
        elif not covered.intersection(jobs):
            add((*jobs, 2), 'sync')
        for i, name in enumerate(('photo', 'view')):
            x = jobs[i]
            if x == 5: continue
            denied = phase and x == 0
            nxt = list(jobs)
            nxt[i] = 5 if denied else x + 1
            action = 'decline' if denied else ('accept','queue','open','close','callback')[x]
            add((*nxt, phase), name + ':' + action)
    return committed, unsafe, first

if __name__ == '__main__':
    if not __debug__: raise RuntimeError('assertions required')
    for mask in range(16):
        covered = {i+1 for i in range(4) if mask & (1 << i)}
        total, bad, witness = check(covered)
        assert total and (bad == 0) == (mask == 15)
        print(f'{mask:04b}', total, bad, witness)
