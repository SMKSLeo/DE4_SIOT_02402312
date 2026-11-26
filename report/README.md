# Report

IEEE conference format, XeLaTeX. `main.tex` holds the finished cover and the outline of
the six-page body; the wording of the report is the author's own.

Build on Overleaf (compiler: XeLaTeX) or locally with `latexmk` (`latexmkrc` selects
XeLaTeX). The cover needs the Imperial Sans Text fonts and the Imperial logo in
`Fonts/` and `Images/`; they are licensed for university business only, so they are not
in this repository (git-ignored). Add them locally to build.

Numbers and figures: `python tools/reproduce.py` (from the repository root) writes
`generated/numbers.tex`, which `main.tex` inputs, and the figures in `figures/`. Write
`\HsTE~cm` instead of typing 1.69 cm; after new data, re-run the script and every value
in the report updates together. Upload both folders with the source when building on
Overleaf.

Before submitting: tag the code (`git tag v1.0-submission && git push --tags`) so the
cover's QR code points at the submitted version, set the video link, and make sure the
markers can open the repository.
