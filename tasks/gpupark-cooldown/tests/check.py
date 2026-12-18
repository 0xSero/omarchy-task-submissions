import copy
import json
import subprocess
import sys

sys.path.insert(0, "/app")
from broker import replay


def verify(events, expected):
    saved = copy.deepcopy(events)
    actual = replay(events)
    assert actual == expected, (saved, actual, expected)
    assert events == saved, "Changed the event log"
    output = subprocess.check_output([sys.executable, "/app/broker.py"],
                                     input=json.dumps(events), text=True, timeout=4)
    assert json.loads(output) == expected


park = [0, "park", "baseline"]
verify([], [])
verify([[1,"free",64],[2,"finish","lost"],[90,"tick"]], [])
verify([[0,"submit","a",8,2,4],[1,"free",7],[4,"free",9],
        [11,"tick"],[12,"tick"],[13,"tick"]],
       [park,[4,"cpu","a"],[12,"restore","baseline"]])

# The first job is too large, two later jobs tie. A stale finish is delivered
# while a different job owns the device. A blocked sample must be forgotten.
verify([[0,"submit","big",12,9,40],[0,"submit","low",2,0,30],
        [1,"submit","x",3,4,8],[1,"submit","y",2,4,10],
        [2,"free",3],[3,"free",50],[4,"cancel","low"],[4,"finish","low"],
        [5,"finish","x"],[5,"free",2],[6,"finish","x"],[7,"free",20],
        [11,"tick"],[12,"cancel","y"],[13,"free",12],[15,"finish","big"],
        [22,"tick"],[23,"tick"]],
       [park,[2,"grant","x"],[4,"cancel","low"],[5,"release","x"],
        [5,"grant","y"],[12,"release","y"],[13,"grant","big"],
        [15,"release","big"],[23,"restore","baseline"]])

verify([[0,"submit","a",1,0,4],[0,"submit","b",2,1,3],[1,"finish","a"],
        [4,"submit","c",3,0,40],[5,"cancel","c"],[12,"tick"],[13,"tick"],
        [14,"submit","next",1,0,2],[16,"cancel","next"],[24,"tick"]],
       [park,[4,"cpu","a"],[4,"cpu","b"],[5,"cancel","c"],
        [13,"restore","baseline"],[14,"park","baseline"],
        [16,"cpu","next"],[24,"restore","baseline"]])

for start in (2, 5, 10):
    verify([[0,"submit","voice",2,1,4],[1,"free",2],[2,"finish","voice"],
            [start,"submit","render",4,1,18],[start,"free",4],[10,"tick"],
            [18,"finish","render"],[25,"tick"],[26,"tick"]],
           [park,[1,"grant","voice"],[2,"release","voice"],
            [start,"grant","render"],[18,"release","render"],
            [26,"restore","baseline"]])
