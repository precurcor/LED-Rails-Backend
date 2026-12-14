"""One stable scene per observation. The bank guard charges for nonzero channels, even at low duty."""
from hashlib import blake2s
from functools import lru_cache
from network import BUDGET

@lru_cache(maxsize=32000)
def rank(trip, line):
    # The position and the date are intentionally absent. A train keeps its
    # priority as it moves, and changing GPS confidence cannot shuffle a bank.
    return blake2s((line+'|'+trip).encode(),digest_size=8).digest()

def compose(graph, items, trace, prior=None):
    """For connected playback retain existing journeys across consecutive polls.
    Never carry a position into the new scene. Its trip must still be present.
    Direction-independent replay has no prior and uses stable per-trip ranking.
    """
    previous,occupied=prior if prior else (set(),set())
    retained=set()
    leds=graph.net['leds']
    entries={}
    for t in trace:
        i,line=t['offset'],t['line']
        tag=rank(str(t.get('trip','')),line),line
        if (t.get('serviceDate'),t.get('trip')) in previous:
            retained.add(i)
        if i not in entries or entries[i]>tag:
            entries[i]=tag
    for i,line,_ in items:
        entries.setdefault(i,(rank('',line),line))
    groups=[[],[]]
    for i,(priority,line) in entries.items():
        groups[leds[i][5]-1].append((priority,i,line))
    page={}
    banks=[]
    hidden=[]
    for bank,(group,limit) in enumerate(zip(groups,BUDGET),1):
        extra=[]
        selected=sorted(group,key=lambda x:(x[1] not in occupied,x[1] not in retained,x[0],x[1])) if prior else sorted(group)
        for priority,i,line in selected[:limit]:
            colour=graph.routes[line]['rgb']
            channels=sorted((j for j,x in enumerate(colour) if x),key=lambda j:-colour[j])
            if not channels:
                raise ValueError('Invalid zero intensity route')
            channel=channels[0]
            page[i]=[0,0,0]
            page[i][channel]=colour[channel]
            # Spend remaining capacity on the largest missing colour components.
            for j in channels[1:]:
                extra.append((-colour[j],priority,i,j))
        count=min(len(group),limit)
        reduced={i for _,_,i,_ in extra}
        for neg,priority,i,j in sorted(extra)[:limit-count]:
            page[i][j]=-neg
        reduced=sum(page[i]!=list(graph.routes[entries[i][1]]['rgb']) for i in reduced)
        hidden.extend(i for _,i,_ in selected[limit:])
        banks.append(dict(bank=bank,requested=len(group),shown=count,hidden=len(group)-count,
                          reduced=reduced,channels=count+min(limit-count,len(extra)),limit=limit))
    return [[[i,page[i]] for i in sorted(page)]],dict(banks=banks,requested=len(entries),shown=len(page),
                 reduced=sum(b['reduced'] for b in banks),hidden=sorted(hidden),shared=len(items)-len(entries))

class Continuity:
    """Priority only, expires on a gap, a new feed generation or a rewind."""
    def __init__(self):
        self.when=self.identity=self.prior=None

    def scene(self,graph,items,trace,now,revision):
        reusable=(self.prior and self.identity==revision and 0<=now-self.when<=12)
        pages,info=compose(graph,items,trace,self.prior if reusable else None)
        occupied={i for i,_ in pages[0]}
        previous={(t['serviceDate'],t['trip']) for t in trace if t['offset'] in occupied}
        self.when,self.identity,self.prior=now,revision,(previous,occupied)
        return pages,info
