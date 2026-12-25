# Making a release

Pushing a version tag makes GitHub build the packages and prepare a draft release. Nobody else sees the draft until you publish it.

## Once: the signing key

The app can update itself, but it only installs a version signed with your key. Whoever has the private key can send software to every user's computer, so treat it as the most important secret of the project.

1. On your own computer, in `desktop/`, after `npm ci`:

   ```sh
   npm run tauri -- signer generate -w ~/earlybird-signing.key
   ```

   Choose a long password when asked. This makes two files: the private key, and the public key ending in `.pub`.
2. Put the private key file and its password in your password manager, and a second copy on a USB stick in a drawer. **If you lose it, installed apps can never update themselves again.** Everyone would have to install a new version by hand.
3. On GitHub, open the repository's **Settings**, then **Environments**, and create one called `release`. Under **Deployment protection rules**, add yourself as a required reviewer, so that no release is built without your click. Limit it to tags that match `v*`.
4. In that environment, add:

   | Kind | Name | Value |
   | --- | --- | --- |
   | Secret | `TAURI_SIGNING_PRIVATE_KEY` | everything in the private key file |
   | Secret | `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | its password |
   | Variable | `UPDATER_PUBLIC_KEY` | everything in the `.pub` file |

5. Delete the private key file from your computer.

The key lives in those places only: your password manager, the USB stick, and GitHub's secrets. Never in the repository or on the server. Without the key, releases are still built, but they cannot update themselves. [Tauri's page on updates](https://v2.tauri.app/plugin/updater/) has the background.

## Each release

1. Set the new version, such as `0.2.0`, in `desktop/src-tauri/tauri.conf.json`, `desktop/src-tauri/Cargo.toml` and `desktop/package.json`. Get that merged into `main`, with green checks.
2. Tag it and push the tag:

   ```sh
   git switch main && git pull
   git tag v0.2.0
   git push origin v0.2.0
   ```

3. On GitHub, under **Actions**, approve the release run and wait for it to finish. It stops if the tag and the version in `tauri.conf.json` differ.
4. Under **Releases**, open the draft. Download the `.deb`, install it and sign in. Try the AppImage as well.
5. Write a few plain lines about what changed, then **Publish**. Installed apps offer the update within a day.

The draft holds the `.deb`, the AppImage, the Chrome extension, `SHA256SUMS`, and for signed releases the `.sig` files and `latest.json`. The app reads `latest.json` from the newest published release, so do not delete it.

If a release is bad, publish a fixed one with a higher version. Apps never go back to a lower one.

## If the signing key leaks

1. Remove the secrets from GitHub, and delete the draft and any release you did not make.
2. Make a new key as above, and publish a new version with it.
3. Tell every user to install that version by hand. Their old app trusts the old key, so it cannot be moved over safely.
