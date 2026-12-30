# Releases

The workflow "Release" builds and tests MASQPro for every system from `master`, waits for the approval of the owner, then publishes the release and turns on the automatic updates. Each version has its text in this folder: `<version>.md`.

## Making a release

1. Raise the version in `gframe/config.h`, write `docs/releases/<version>.md`, and merge both into `master`.
2. Actions, "Release", "Run workflow", tick "publish".
3. After about an hour GitHub asks for the approval. The page of the run shows the text and the SHA-256 of each file.
4. On the page of the run in the browser: "Review deployments", tick "release", "Approve and deploy". A rejected release publishes nothing.

After the approval the workflow signs the APK, uploads the nine files to a draft, compares the SHA-256 of each one, publishes the draft, writes `updates/*.json` and waits until players are offered the version.

Without "publish" the workflow is a rehearsal: it only builds and tests.

If a job fails, use "Re-run failed jobs". GitHub often has no free Mac. A version that is already published is never changed.

## Set-up, once, by the owner

In the repository: Settings, Environments, "New environment", name `release`.

1. "Required reviewers": tick it, add yourself and save. Leave "Prevent self-review" off, or you can't approve a release that you started.
2. "Deployment branches and tags": "Selected branches and tags", add `master`.
3. "Environment secrets": `ANDROID_KEYSTORE_BASE64` (the file of the signing key as base64) and `ANDROID_KEYSTORE_PASSWORD`. Only an approved run on `master` can read them.

The workflow stops at the start when the required reviewer is missing, because GitHub would publish without asking.
