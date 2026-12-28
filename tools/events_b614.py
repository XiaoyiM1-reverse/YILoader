"""Synthetic B6.14 counterexamples, not a hardware model or an ownership grant."""
import argparse
import json
from dataclasses import dataclass, field


@dataclass
class Observer:
    epoch: int = 1
    seen: set = field(default_factory=set)
    reason: str = ''
    stopped: bool = False

    def observe(self, event, epoch):
        if self.stopped or epoch != self.epoch:
            return
        if event == 'timeout':
            self.stopped = True
            self.reason = 'deadline: retain original owner'
        elif event in ('submit', 'callback', 'unstable', 'pending', 'busy', 'invalid'):
            self.seen.clear()
            self.reason = event
        elif event == 'restart':
            self.epoch += 1
            self.seen.clear()
            self.reason = ''
        elif event in REQUIRED:
            if event == 'closed' or 'closed' in self.seen:
                self.seen.add(event)
                self.reason = ''

    def result(self):
        if self.stopped:
            return 'fallback'
        if self.reason:
            return 'revoked'
        return 'unknown' if REQUIRED - self.seen else 'model_candidate'


# Explicit synthetic barriers, not inferred from register snapshots.
REQUIRED = {'closed', 'callbacks_done', 'host_done', 'bus_done', 'irq_done', 'card_ready'}
START = 'closed submit closed callbacks_done return host_done'
END = 'write bus_done exit irq_done ready card_ready'
GOOD = START + ' ' + END


def decode(raw):
    # Fields below are observations, never the hidden sequence of bus events.
    if raw in ('dma_change', 'sys_change'):
        return 'unstable'
    if raw in ('status02', 'status0A'):
        return 'pending'
    if raw in ('dat0_low', 'tran_not_ready'):
        return 'busy'
    if raw == 'cmd13_no_response':
        return 'invalid'
    if raw in ('signal0A', 'signalC0', 'gated_zero', 'dma00100401', 'dma00100403', 'remaining0',
               'irq0', 'reset_return', 'status00'):
        return 'sample_only'
    if raw not in REQUIRED | {'submit', 'restart', 'callback', 'timeout'}:
        raise ValueError(raw)
    return raw


def replay(name, script, expected, verbose):
    o = Observer()
    # The oracle alone tracks hidden completions and actual pending interrupts.
    outstanding = set()
    signal = 0
    stamps, trace, observations = {}, [], []
    for seq, token in enumerate(script.split(), 1):
        raw, _, generation = token.partition('@')
        epoch = int(generation or o.epoch)
        visible = None
        if raw.startswith('signal'):
            signal = int(raw[6:], 16)
        if raw in ('submit', 'hidden_submit', 'callback'):
            outstanding.update(('return', 'write', 'exit', 'ready'))
            stamps['submit'] = seq
        if raw in ('return', 'write', 'exit', 'ready'):
            outstanding.discard(raw)
            stamps[raw] = seq
        elif raw == 'irq0A':
            outstanding.update(('02', '08'))
        elif raw == 'dispatch':
            for bit in ('08', '02'):
                if bit in outstanding and signal & int(bit,16):
                    outstanding.remove(bit)
                    break
        elif raw.startswith('status') and raw != 'status00':
            if sum(int(x,16) for x in outstanding & {'08','02'}) != int(raw[6:],16):
                raise AssertionError('status mismatch: '+name)
            visible = decode(raw)
            observations.append((raw, epoch))
            o.observe(visible, epoch)
        elif raw != 'hidden_submit':
            visible = decode(raw)
            observations.append((raw, epoch))
            o.observe(visible, epoch)
        verdict = o.result()
        if verdict == 'model_candidate' and outstanding:
            raise AssertionError((name, seq, token, outstanding))
        trace.append(dict(seq=seq, epoch=epoch, token=token, visible=visible,
                          verdict=verdict, reason=o.reason or sorted(REQUIRED-o.seen),
                          outstanding=sorted(outstanding)))
    if o.result() != expected:
        raise AssertionError((name, expected, trace[-1]))
    if verbose:
        print(json.dumps(dict(name=name, stamps=stamps, trace=trace)))
    else:
        print(name, o.result(), trace[-1]['reason'], stamps)
    return observations, trace


def main(verbose=False):
    cases = {
        'A-gated-clean': (START+' write exit ready gated_zero gated_zero', 'unknown'),
        'A-gated-pending': (START+' write irq0A ready gated_zero gated_zero', 'unknown'),
        'B-read': (START+' exit irq_done ready card_ready remaining0 dma00100401 write', 'unknown'),
        'B-write': (START+' exit irq_done ready card_ready remaining0 dma00100403 write', 'unknown'),
        'C-enabled': (START+' write bus_done ready card_ready irq0A signal0A status0A dispatch exit irq0 status02', 'revoked'),
        'C-masked': (START+' write bus_done ready card_ready irq0A signalC0 status0A dispatch irq0 status0A', 'revoked'),
        'D-dat0': (START+' write bus_done exit irq_done dat0_low reset_return timeout', 'fallback'),
        'D-response': (START+' write bus_done exit irq_done cmd13_no_response reset_return timeout', 'fallback'),
        'D-ready': (START+' write bus_done exit irq_done tran_not_ready timeout', 'fallback'),
        'E-gap': (START+' write exit ready status00 hidden_submit return write exit ready status00', 'unknown'),
        'E-stable': (START+' write exit ready status00 status00', 'unknown'),
        'E-dma': (GOOD+' dma_change', 'revoked'),
        'E-sys': (GOOD+' sys_change', 'revoked'),
        'F-callback': (GOOD+' callback', 'revoked'),
        'F-old-irq': (GOOD+' restart '+START+' write bus_done ready card_ready irq_done@1', 'unknown'),
    }
    results = {k: replay(k, s, v, verbose) for k,(s,v) in cases.items()}
    for a,b in [('A-gated-clean','A-gated-pending'), ('E-gap','E-stable')]:
        if results[a][0] != results[b][0]:
            raise AssertionError('observations differ: '+a)
    for k in ('F-callback','E-dma','E-sys'):
        if results[k][1][-2]['verdict'] != 'model_candidate':
            raise AssertionError('no initial candidate: '+k)
    controls = [GOOD+' gated_zero', GOOD+' remaining0', START+' irq0A signal0A dispatch dispatch '+END+' irq0', GOOD,
                GOOD+' status00', GOOD+' restart '+GOOD]
    for group,script in zip('ABCDEF',controls):
        replay(group+'-control',script,'model_candidate',verbose)
    if not verbose:
        print('PASS:',len(cases),'negative traces,',len(controls),'controls; no hardware operations')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trace',action='store_true',help='emit JSONL event histories')
    main(parser.parse_args().trace)
