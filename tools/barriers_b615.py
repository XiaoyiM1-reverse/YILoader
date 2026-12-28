"""Abstract acknowledgement ordering only; no hardware or firmware access."""
steps = ('drain','sync','unmount','io_done','bus_done','irq_done','card_ready','release','claim')

def replay(events, epoch=2):
    cursor = 0
    touched = False
    for tag, event in events:
        if tag != epoch: continue
        if event == 'timeout' or event == 'late_io': break
        if event != steps[cursor]: break
        cursor += 1
        # Issuing unmount can change state before its acknowledgement.
        if event == 'sync': touched = True
        if event == 'claim': return 'new'
    return 'isolated' if touched else 'verify_oem'

if __name__ == '__main__':
    if not __debug__: raise RuntimeError('assertions required')
    clean = [(2, s) for s in steps]
    assert replay(clean) == 'new'
    count = 0
    for i, s in enumerate(steps):
        before, after = clean[:i], clean[i+1:]
        for injection in ([], [(1,s)], [(2,'timeout')], [(2,'late_io')]):
            assert replay(before + injection + after) == ('isolated' if i >= 2 else 'verify_oem')
            count += 1
        if i:
            swapped = clean.copy()
            swapped[i-1], swapped[i] = swapped[i], swapped[i-1]
            assert replay(swapped) != 'new'
            count += 1
    print('control: new; blocked malformed sequences:', count)
