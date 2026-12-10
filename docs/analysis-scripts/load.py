import sys, numpy as np, pandas as pd
sys.path.insert(0, 'analysis')
from honestsignal.rawfile import read_hsr
nodes = pd.read_csv('data/private/cotest/node_jumps.csv')
for sid in nodes.session_id.unique():
    rf = read_hsr(f'data/private/cotest/raw/{sid}.hsr')
    seq = nodes[nodes.session_id==sid].seq.iloc[0]
    print(seq, sid[:8], 'odr', round(rf.odr_hz,3) if hasattr(rf,'odr_hz') else '', 'windows', [(w.jump_index, w.first_frame, len(w.frames) if hasattr(w,'frames') else None) for w in rf.windows])
