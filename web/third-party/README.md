# Offline QR reader

The gate worker loads [jsQR](https://github.com/cozmo/jsQR) 1.4.0 locally under [Apache-2.0](jsQR.LICENSE). The two files originate in the npm archive [jsqr-1.4.0.tgz](https://registry.npmjs.org/jsqr/-/jsqr-1.4.0.tgz). Only trailing whitespace and final line endings were normalized. No runtime registry, CDN, telemetry or remote image processing is used.

- npm integrity `sha512-dxLob7q65Xg2DvstYkRpkYtmKm2sPJ9oFhrhmudT1dZvNFFTlroai3AWSpLey/w5vMcLBXRgOJsbXpdN9HzU/A==`
- Local SHA-256 for jsQR.js is `9fe288a770b80532943291c7f756ad0df4e8e98ad52403f8dd3848260838d090` before the attribution comment.
- Local SHA-256 for jsQR.LICENSE is `b40930bbcf80744c86c46a12bc9da056641d722716c378f5659b9e555ef833e1`.

Review upgrades explicitly, update the local digest, bump the shell cache and exercise the offline camera on a synthetic visitor pass. Reverting this change also requires reverting the worker reference and updating the cache version.
