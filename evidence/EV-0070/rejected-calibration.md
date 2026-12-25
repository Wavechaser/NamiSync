# Rejected calibration, excluded from acceptance

At cc4643b8a380f1dcc68105130cfe6cca778ab36c the v1 checker required
sample PID 49764 to equal launcher PID 39728 in the seed 1 calibration
on the reference venv. It failed that predicate. Windows launches the
interpreter as a child of the venv executable. A separate subprocess
check confirmed the relationship. BUG-0507 corrected attribution at
c60673a6. Calibration was recollected with v2 before any holdout.
The measured operation and budget did not change.
