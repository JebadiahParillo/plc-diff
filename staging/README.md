# Staging

Sample exports for the `staging` workflow. A PR that changes them runs the
pre-release image (`ghcr.io/jebadiahparillo/plc-diff:rc`) as a user's CI
would and should get one plc-diff comment. To test a release candidate:
push a `v*-rc*` tag (the `image` workflow moves `:rc`), then open a PR that
edits `plc/project.xml`, for example by copying
`tests/fixtures/plcopen/sample-b/project.xml` over it.
