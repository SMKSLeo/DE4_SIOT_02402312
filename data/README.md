# Data

Nothing personal is committed. This folder holds:

| Path | Content | In git |
| --- | --- | --- |
| `sample/` | synthetic data from `honestsignal.simulate`: one set of six jumps as an HSR1 raw file | yes |
| `private/` | local exports, e.g. the My Jump Lab history from `tools/import_myjumplab.py` | no (git-ignored) |
| `raw/` | anything copied off the phone or the node | no (git-ignored) |

Real data live in the Supabase project (row-level security, pseudonymous athlete code).
Markers can be given read access to the aggregates through the published REST view
(`docs/data-format.md#published-rest-data`) or a temporary viewer account.

Regenerate the samples:

```bash
cd analysis
python -m honestsignal.simulate --jumps 6 --seed 1 --hsr ../data/sample/sim_set.hsr
# add --csv FILE for a CSV of raw frames (gx,gy,gz,ax,ay,az)
```
