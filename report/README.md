# Report

IEEE conference format, XeLaTeX. `main.tex` holds the finished cover and the outline of
the six-page body; the wording of the report is the author's own.

Build on Overleaf (compiler: XeLaTeX) or locally with `latexmk` (`latexmkrc` selects
XeLaTeX). The cover needs the Imperial Sans Text fonts and the Imperial logo in
`Fonts/` and `Images/`; they are licensed for university business only, so they are not
in this repository (git-ignored). Add them locally to build.

Before submitting: tag the code (`git tag v1.0-submission && git push --tags`) so the
cover's QR code points at the submitted version, set the video link, and make sure the
markers can open the repository.
