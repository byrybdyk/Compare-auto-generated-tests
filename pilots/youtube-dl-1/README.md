# Pilot pair youtube-dl/1

BugsInPy revision `11c5f1eea954a42132cfd06bf257766a7963e0fd` identifies
Buggy as `99036a1298089068dcf80c0985bfcc3f8c24f281` and Fixed as
`1cc47c667419e0eadc0a6989256ab7b276852adf`. The public target is
`match_str(filter_str, dct)`. It is a deterministic metadata predicate
with JSON-compatible inputs and no setup or external services.

The catalog lists Python 3.7.0. This pilot uses Python 3.7.17, from the same
minor series, with the base image and upstream archive checksums pinned in
the Dockerfile. The checked entry point requires only the standard library.
Both revisions run in separate unprivileged read-only containers without
network access. The QA image places the original Fixed regression test over
the older test in Buggy. Both runs therefore use identical assertions while
keeping all evaluated library source files byte-for-byte unchanged.

The context supplied by this pilot is `buggy-context.txt` with either
`full.txt` or `short.txt`. The context SHA-256 is
`744b99b6fe06269f45279791fa5c3bf37e41ad3d334b36c6d361a131d53093f7`.
The extractor selects the three upstream function definitions and omits an
upstream comment that links to repository history. The generator should
receive only these text payloads and the Method A or C prompt. The QA
image and this provenance record stay on the evaluation side.

On Docker Desktop 4.96.0, Engine 29.9.1, the public signature and JSON
round-trip passed on both revisions. The upstream `test_match_str` reported
one assertion failure on Buggy and passed on Fixed. See the repository README
for the repeatable command.
