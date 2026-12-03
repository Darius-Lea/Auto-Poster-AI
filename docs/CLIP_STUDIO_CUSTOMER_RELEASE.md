# Clip Studio customer beta

This release adds a simple homepage and a guided way to import a video, make up to four separate, captioned clips, and download the one a customer likes. It does not auto-post the batch to social media.

## Deploy and check separately from the legacy publisher

- The lightweight Render preview cannot render and must not be promoted as a working editor. Use the separate customer app with `Dockerfile.app`; do not modify the working Facebook publisher, its credentials, or its schedules.
- The opt-in `render-clip-pilot.yaml` stages the full editor separately with owner login and customer signup off. It does not apply itself. Before opening signups, configure and verify account email, validate an actual link on that host, and set a budget.
- Confirm compute and storage budget first. Use persistent storage for the account database, model cache and private clip files. Keep one web worker and one serial render queue. Do not copy or replace a live account database without a migration and rollback plan.
- Configure the customer host, account/session secrets and account-verification email in the service’s secret settings. Supply the canonical HTTPS URL so verification emails point to the correct site. Do not bypass email verification for customers.
- Provision and verify the official speech model on the intended host before enabling rendering. Confirm `AUTOPOST_CLIP_ENABLED=true` and `AUTOPOST_PREVIEW_MODE=false` on the separate test service. Model verification and working health checks are both required, but health checks alone are not a release test.
- Test from a new customer account on a phone: register, receive and open the verification email, paste an authorized public direct MP4/WebM link, render four choices from a long enough video, play each, and download the chosen MP4 and captions. Then test a supported public YouTube video and a local upload. If a provider refuses the import, leave the upload fallback available; do not bypass the provider or network controls.
- Confirm that a different account cannot fetch these outputs, that deleting a test batch clears its files, and that no social post was queued. Test the 500/timeout and short-source states. Compare CPU, memory, disk and actual completion time with the planned beta’s limits before granting customer access.
- A normal Facebook, Instagram or TikTok post URL is not a supported import. Do not promise an arbitrary-link downloader or a guaranteed viral outcome. Short inputs or clips rejected by the quality check may produce fewer than four choices.

## Original downloads

On the full service, **Download original** uses the same authorized public-link importer and account limits as Clip Studio. It does not depend on speech-model readiness. When supported, the supplied media stream is saved as received, without clipping, captions, re-encoding or publishing. For stream-based sources such as YouTube, compatibility depends on an available supported progressive representation. Test a public direct file on the intended host, confirm the output matches the input bytes, and verify that no other account can retrieve it.
