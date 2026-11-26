# Data

| Path | Content | In git |
| --- | --- | --- |
| `public/` | de-identified data released for the report, with [`DATASHEET.md`](public/DATASHEET.md) and `MANIFEST.json` (rows and SHA-256 per file) | only the files listed in the manifest |
| `sample/` | synthetic data from `honestsignal.simulate`: one set of six jumps as an HSR1 raw file | yes |
| `private/` | local exports, e.g. the cleaned My Jump Lab history from `tools/import_myjumplab.py` | no (git-ignored) |
| `raw/` | anything copied off the phone or the node | no (git-ignored) |

The full data live in the Supabase project (row-level security, pseudonymous athlete
code). `public/` is regenerated from it, never edited by hand:

```bash
python tools/export_public.py --myjumplab data/private/myjumplab_clean.csv
python tools/reproduce.py            # the report's numbers and figures from public/
```

Each table is rebuilt from an allowlist (`analysis/honestsignal/public.py`) and refused
if it holds a clock time, an e-mail address, a UUID, a URL or a non-pseudonymous code.
Writing a file is not releasing it: review it, then commit it. Markers can also be given
read access to the daily CMJ means through the published REST view
(`docs/data-format.md#published-rest-data`).

Regenerate the samples:

```bash
cd analysis
python -m honestsignal.simulate --jumps 6 --seed 1 --hsr ../data/sample/sim_set.hsr
# add --csv FILE for a CSV of raw frames (gx,gy,gz,ax,ay,az)
```
