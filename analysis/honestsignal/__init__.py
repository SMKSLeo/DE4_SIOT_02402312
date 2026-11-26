"""HonestSignal analysis package.

Noise-aware analysis for single-athlete readiness monitoring:

- ``detector``     Python reference of the on-device CMJ detector (mirrors firmware/node/src/hs_core)
- ``phases``       gyro-aided orientation and impulse-momentum phase analysis of raw windows
- ``simulate``     physics-consistent synthetic CMJ IMU data for tests and demos
- ``rawfile``      reader and writer for the node's HSR1 raw files
- ``reliability``  typical error, minimal detectable change, combined error
- ``agreement``    Bland-Altman agreement and day-split bias calibration (node vs video)
- ``pairing``      order-preserving pairing of video labels with node jumps
- ``myjumplab``    parse and clean My Jump Lab exports
- ``public``       de-identified, publishable tables (data/public/)
- ``baseline``     warm-up rule, count-based baselines, EWMA trend, Kalman level update
- ``readiness``    multi-domain, noise-aware daily summary for the coach
- ``checkin``      parser and validator for pasted daily check-ins
- ``whoop``        WHOOP webhook verification and API mapping
"""

__version__ = "0.1.0"
