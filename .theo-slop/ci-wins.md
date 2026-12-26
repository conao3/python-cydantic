# CI execution time

One opportunity in ci.yml, Install Poetry. The existing setup-python
step has no cache configured. Enable its pip cache with poetry.lock as
cache-dependency-path and ensure pipx uses pip. If pipx selects uv,
a pip cache will miss that work. Check the backend on the runner first.

On this Linux VM with Python 3.12.14 and pipx 1.22.0, timed
`python -m pipx install --backend pip 'poetry>=2,<3'` twice with fresh
PIPX_HOME, PIPX_BIN_DIR and PIPX_MAN_DIR each time, version check disabled
and one initially empty PIP_CACHE_DIR shared across runs. Both installed
Poetry 2.5.3. Cold 39.524 s, warm 6.010 s, gross reduction **33.514 s**
for the install step in this pair. With default backend selection a separate
pair took 7.583 s and 0.404 s, a 7.179 s difference without backend isolation.

These are local execution measurements. Hosted Python 3.14 timings, cache
transfer overhead and net savings remain unmeasured. Excludes queue time.
No additional credit for Poetry dependency caching without measurements.
One job, one install of project dependencies, one suite, no repeated builds
or forced serial jobs. Ref concurrency cancels obsolete runs and timeout is
15 minutes. No action reference changes required.
