# HonestSignal

**Separating real change from noise in single-athlete readiness monitoring.**
DESE71003 Sensing and Internet of Things coursework, MEng Design Engineering, Imperial College London.

> Work in progress. This first commit contains the node bring-up firmware;
> the node firmware, server, analysis package and dashboard follow.

A waist-worn IMU node measures countermovement jumps (CMJ) at 800 Hz and uploads them
over HTTPS. The system combines them with a daily check-in, a training log and WHOOP
data, and judges every change against the athlete's own measurement noise, so the coach
can tell a real decline from a bad day of measuring.

## Start here

| You want to | Go to |
| --- | --- |
| Flash and check a new node | [`firmware/README.md`](firmware/README.md) |

## Repository layout

```
firmware/
  selftest/        day-one bring-up checks for the M5StickS3
  node/src/hs_core portable C++ shared by the sketches and host tests
tools/             helper scripts (CA certificate header generator)
.github/workflows/ CI: firmware compile and consistency checks
```

## Data and privacy

No personal or health data is committed. Secrets (`secrets.h`, `.env`) are git-ignored.
Imperial brand fonts and logos are excluded from the repository.

## Licence

MIT, see [LICENSE](LICENSE).
