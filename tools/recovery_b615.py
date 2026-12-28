"""B6.15: offline ownership protocol specification. No device, filesystem or time I/O."""
from dataclasses import dataclass, field
from random import Random
import sys

OEM, NEW, NONE, UNKNOWN = 'OEM', 'NEW', 'NONE', 'UNKNOWN'


def check(condition, message='protocol invariant'):
    if not condition:
        raise AssertionError(message)


@dataclass
class Model:
    owner: str = OEM
    volume: str = OEM
    phase: str = 'running'
    epoch: int = 0
    card: int = 1
    changed: bool = False
    first_error: str = ''
    entries: int = 0
    returns: int = 0
    handles: int = 0
    pending: dict = field(default_factory=dict)
    done: set = field(default_factory=set)
    trace: list = field(default_factory=list)

    def record(self, event):
        check(self.volume == NONE or self.volume == self.owner)
        check(self.owner not in (NONE, UNKNOWN) or not self.pending)
        check(all(tag == (self.epoch, self.owner, self.card) for tag in self.pending.values()))
        check(not self.done.intersection(self.pending.items()))
        check(self.phase != 'running' or (self.owner == self.volume == OEM and not self.changed))
        check(self.owner != UNKNOWN or self.phase == 'isolated')
        check(0 <= self.entries - self.returns <= 1)
        self.trace.append((len(self.trace), self.epoch, self.phase, self.owner, self.volume,
                           self.card, len(self.pending), self.handles, event, self.first_error))

    def fail(self, why, uncertain=False):
        self.first_error = self.first_error or why
        if uncertain:
            self.owner = self.volume = UNKNOWN
        self.phase = 'isolated'
        self.record(why)
        return False

    def start(self, invalid=''):
        check(self.phase == 'running')
        if self.pending or self.handles:
            self.record('defer until previous epoch drains')
            return False
        self.first_error = ''
        if invalid:
            self.first_error = invalid
            self.record(invalid)
            return False
        self.epoch += 1
        self.done.clear()  # acknowledgements from prior epochs cannot match a new tag
        self.phase = 'admitting'
        self.record('preflight OK')
        return True

    def submit(self, who, name, internal=False):
        allowed = self.phase in ('admitting', 'active', 'running') or (
            internal and self.phase in ('draining', 'sync', 'unmount'))
        if (not allowed or who not in (OEM, NEW) or who != self.owner or who != self.volume
                or name in self.pending or (name,(self.epoch,who,self.card)) in self.done or self.card != 1):
            self.record('deny '+name)
            return False
        self.pending[name] = (self.epoch, who, self.card)
        self.record('submit '+name)
        return True

    def complete(self, name, tag, error=''):
        if self.phase == 'isolated' or name not in self.pending or self.pending[name] != tag:
            self.record('ignore stale/duplicate '+name)
            return False
        del self.pending[name]
        self.done.add((name,tag))
        if error:
            return self.fail(error)
        self.record('complete '+name)
        return True

    def freeze(self):
        check(self.phase in ('admitting', 'active'))
        self.phase = 'draining'
        self.record('block external')

    def candidate(self):
        check(self.phase == 'draining')
        if self.pending or self.handles:
            return False
        self.phase = 'candidate'
        self.record('candidate')
        return True

    def cancel(self, why):
        if self.changed or self.phase not in ('candidate', 'draining') or self.card != 1:
            return self.fail(why)
        self.first_error = why
        self.phase = 'running'  # old requests still belong to OEM
        self.record('OEM resumed')
        return False

    def transfer(self, fault=''):
        check(self.phase == 'candidate' and not self.pending and not self.handles)
        src = self.owner
        dst = NEW if src == OEM else OEM
        token = (self.epoch, self.card)
        if fault in ('late read', 'retry', 'async close'):
            return self.cancel(fault)
        self.changed = True
        for stage in ('sync', 'unmount'):
            self.phase = stage
            req = f'{self.epoch}:{src}:{stage}'
            check(self.submit(src, req, internal=True))
            if fault == stage+' timeout':
                return self.fail(fault)
            check(self.complete(req, self.pending[req]))
            if fault in (stage+' refused', stage+' error slot', stage+' write failed'):
                return self.fail(fault)
            if fault == stage+' lost reply':
                return self.fail(fault, uncertain=True)
        self.volume = NONE
        self.phase = 'checking'
        self.record('volume detached')
        for test in ('cmd13', 'ready', 'dat0', 'dma', 'irq'):
            if fault == test:
                return self.fail(test)
            self.record(test+' OK')
        self.owner = NONE
        self.phase = 'released'
        self.record('exclusive release')
        check(not self.submit(src, 'after release') and not self.submit(dst, 'before claim'))
        if fault == 'swap':
            self.card += 1
        if fault in ('stale callback', 'late submit'):
            self.epoch += 1  # invalidate the transition ticket, never accept old work
        if token != (self.epoch, self.card):
            return self.fail(fault)
        self.owner = dst
        self.phase = 'initializing'
        self.record('claim')
        if fault in ('init', 'mount failed', 'mount lost reply'):
            return self.fail(fault, uncertain=fault == 'mount lost reply')
        self.volume = dst
        if dst == NEW:
            self.entries += 1
            if fault in ('early return', 'hang'):
                return self.fail(fault)
            self.phase = 'active'
        else:
            if fault == 'health failed':
                return self.fail(fault)
            self.returns += 1
            self.changed = False
            self.phase = 'running'
        self.record('ready')
        return True


def prepared(reverse=False):
    m = Model()
    check(m.start())
    m.freeze()
    check(m.candidate())
    if reverse:
        check(m.transfer())
        m.freeze()
        check(m.candidate())
    return m


def matrix():
    for why in ('truncated', 'wrong version', 'entry bounds', 'stack overlap'):
        m = Model()
        check(not m.start(why) and m.phase == 'running' and m.entries == 0)
        yield 1, m
    m = Model()
    check(m.start() and m.submit(OEM, 'posted'))
    m.handles = 1
    m.freeze()
    check(not m.submit(OEM, 'replay') and not m.candidate())
    check(not m.cancel('deadline') and m.phase == 'running')
    check(not m.start())
    check(m.complete('posted', m.pending['posted']))
    m.handles = 0
    yield 2, m
    for group, faults in [
        (3, ('late read', 'retry', 'async close')),
        (4, ('sync write failed', 'sync timeout', 'sync error slot')),
        (5, ('unmount refused', 'unmount lost reply', 'unmount timeout')),
        (6, ('cmd13', 'ready', 'dat0', 'dma', 'irq')),
        (7, ('late submit', 'swap', 'stale callback')),
        (8, ('init', 'early return', 'hang')),
        (9, ('mount failed', 'mount lost reply', 'health failed', 'sync timeout', 'dma')),
    ]:
        for why in faults:
            m = prepared(group == 9)
            check(not m.transfer(why) and m.first_error == why)
            if group == 3:
                check(m.phase == 'running' and not m.changed)
            else:
                check(m.phase == 'isolated' and not m.returns)
                check(not m.submit(OEM,'OEM retry') and not m.submit(NEW,'NEW retry'))
            yield group, m
    m = prepared()
    check(m.transfer() and m.submit(NEW,'write'))
    tag = m.pending['write']
    m.freeze()
    check(not m.candidate() and m.complete('write',tag) and not m.complete('write',tag))
    check(m.candidate() and m.transfer())
    yield 9, m
    m = prepared()
    check(not m.cancel('timeout'))
    for i in range(2):
        check(m.start())
        check(m.submit(OEM,'current'+str(i)))
        name='current'+str(i)
        check(not m.complete(name,(m.epoch-1,OEM,m.card)))
        check(m.complete(name,m.pending[name]))
        for who in (OEM,NEW):
            m.freeze()
            check(m.owner == who and m.candidate() and m.transfer())
        for op in ('replay', 'shoot'):
            name = op+str(i)
            check(m.submit(OEM,name) and m.complete(name,m.pending[name]))
    check(m.entries == m.returns == 2 and not m.pending and not m.handles)
    yield 10, m


def stress(seed=615, rounds=1000):
    """Seeded legal traces with shuffled completions, invalid messages and terminal faults."""
    from collections import Counter
    rng = Random(seed)
    stats = Counter()
    faults = ('sync timeout','unmount lost reply','dma','swap','late submit',
              'mount failed','mount lost reply','unmount refused','irq','ready')
    for case in range(rounds):
        m = Model()
        previous = {}
        # Run at least one full round before injecting failures on either side.
        limit = rng.randint(2,5)
        side = rng.choice((OEM,NEW))
        fault = rng.choice(faults+('completion','cancel','none'))
        for cycle in range(limit):
            check(m.start())
            for who in (OEM,NEW):
                inject = fault if cycle == limit-1 and who == side else 'none'
                names = ['A','B','C']
                rng.shuffle(names)
                for name in names:
                    check(m.submit(who,name) and not m.submit(who,name))
                    tag = m.pending[name]
                    if (who,name) in previous:
                        stale = previous[who,name]
                        check(stale != tag and not m.complete(name,stale,'stale error'))
                        check(m.pending[name] == tag and not m.first_error)
                        stats['reuse'] += 1
                    previous[who,name] = tag
                m.freeze()
                check(not m.candidate())
                rng.shuffle(names)
                for name in names:
                    tag = m.pending[name]
                    check(not m.complete(name,(m.epoch,who,m.card+1)))
                    check(not m.complete(name,(m.epoch,NEW if who==OEM else OEM,m.card)))
                    if inject == 'completion' and name == names[-1]:
                        check(not m.complete(name,tag,'media error'))
                        check(m.first_error == 'media error')
                        break
                    check(m.complete(name,tag) and not m.complete(name,tag,'duplicate error'))
                    check(not m.first_error and not m.submit(who,name,internal=True))
                if inject == 'cancel':
                    check(not m.cancel('deadline'))
                    if who == OEM:
                        check(m.phase == 'running' and m.first_error == 'deadline')
                        stats['cancelled'] += 1
                        break
                elif inject != 'completion':
                    check(m.candidate())
                    if inject == 'none':
                        check(m.transfer())
                        continue
                    check(not m.transfer(inject))
                check(m.phase == 'isolated' and m.first_error)
                locked = (m.first_error,m.owner,m.volume,m.epoch,m.entries,m.returns,dict(m.pending))
                for _ in range(rng.randint(4,16)):
                    op = rng.randrange(4)
                    if op == 0:
                        check(not m.fail('secondary error'))
                    elif op == 1:
                        check(not m.cancel('forced resume'))
                    elif op == 2:
                        check(not m.submit(rng.choice((OEM,NEW)),'late',internal=True))
                    else:
                        name,tag = next(iter(m.pending.items()),('A',previous[who,'A']))
                        check(not m.complete(name,tag))
                    check(m.phase=='isolated' and locked == (m.first_error,m.owner,m.volume,
                          m.epoch,m.entries,m.returns,m.pending))
                    stats['locked_checks'] += 1
                stats['isolated'] += 1
                break
        check(m.phase in ('isolated','running'))
        if fault=='none':
            check(m.entries == m.returns == limit and m.phase=='running')
            stats['clean'] += 1
        stats['events'] += len(m.trace)
    check(stats['clean'] + stats['cancelled'] + stats['isolated'] == rounds)
    return dict(sorted(stats.items()))


if __name__ == '__main__':
    from collections import Counter
    cases = list(matrix())
    counts = Counter(g for g,m in cases)
    check(set(counts)==set(range(1,11)))
    for i,(g,m) in enumerate(cases):
        if '--trace' in sys.argv:
            for event in m.trace: print(g,i,*event)
    print('PASS',len(cases),'cases',sum(len(m.trace) for _,m in cases),'events',sorted(counts.items()))
    if '--stress' in sys.argv:
        print('stress seed=615 rounds=1000',stress())
