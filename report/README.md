# Report

The report itself was submitted as a PDF and is not in this repository. This folder holds
what `tools/reproduce.py` generates for it (`generated/` and `figures/`) and `main.tex`,
an early outline in IEEE conference format (XeLaTeX) from before the report was written.
The report's AI declaration says where AI was used.

Build on Overleaf (compiler: XeLaTeX) or locally with `latexmk` (`latexmkrc` selects
XeLaTeX). The cover needs the Imperial Sans Text fonts and the Imperial logo in
`Fonts/` and `Images/`; they are licensed for university business only, so they are not
in this repository (git-ignored). Add them locally to build.

Numbers and figures: `python tools/reproduce.py` (from the repository root) writes
`generated/numbers.tex`, which `main.tex` inputs, and the figures in `figures/`. Write
`\HsTE~cm` instead of typing 1.69 cm; after new data, re-run the script and every value
in the report updates together. Upload both folders with the source when building on
Overleaf.

The submitted state of the code is tagged `v1.0-submission`.
