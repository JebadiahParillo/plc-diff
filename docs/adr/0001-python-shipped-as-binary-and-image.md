# Python, shipped closed as binaries and a container image

plc-diff is written in Python 3.12+ with the standard library plus `defusedxml`. It must stay closed source for the market test, so it never ships as source: people get PyInstaller binaries for Linux, Windows and macOS, and CI uses a public container image on ghcr.io (`uses: docker://ghcr.io/...` on GitHub, `image:` on GitLab), which needs no public action repo. Python wins because Jeb knows it, the compliance kit can import the library, and Bet 3's S7-300 upload builds on python-snap7.

## Considered options

- **Go**: one static binary per OS and harder to read back than a PyInstaller bundle. Rejected: a second language for a one-person project, and Bet 3's PLC upload library is Python.
- **A JavaScript or composite GitHub Action**: the usual way to ship a CI step, but its code must sit in a public repo.
- **A PyPI wheel**: ships readable source.

## Consequences

- A PyInstaller bundle can be unpacked; closed here means "not published", not "hidden from a determined reader". Fine for a market test.
- Binaries are built on each OS's CI runner; macOS runners use more of the private repo's free minutes, so they run only on release tags.
