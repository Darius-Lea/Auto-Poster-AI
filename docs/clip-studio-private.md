# Run Clip Studio privately with no hosting fee

Use an existing computer running Docker Compose. This is a **private owner test**, not a public launch or a replacement for the existing Auto Poster site. It cannot affect your existing Facebook settings. Keep it on the local computer; do not expose port 8787 to the public internet.

In the checkout, make two random values and save them outside the repository. On macOS, Linux or Windows Subsystem for Linux, run this once:

```sh
umask 077
set -C
python3 -c 'import secrets; print("CLIP_OWNER_PASSWORD="+secrets.token_urlsafe(24)); print("CLIP_SESSION_SECRET="+secrets.token_urlsafe(40))' > "$HOME/.autoposter-clip-private.env"
set +C
```

Then start the Studio:

```sh
docker compose --env-file "$HOME/.autoposter-clip-private.env" -f compose.clip-private.yaml up --build
```

The first run needs internet access, free disk space, and time to download and verify the speech model before the editor opens. Once started, open [owner sign-in](http://127.0.0.1:8787/login), expand **Owner controls**, and use the value of `CLIP_OWNER_PASSWORD` from your private file. Do not share it in chat. Then open [Clip Studio](http://127.0.0.1:8787/clips).

Paste a directly downloadable public MP4 or WebM you have permission to use, check the permission box, and choose **Make my clips** or **Download original**. If the host uses an outbound proxy, paste-link import stays off and you can choose a video file instead. YouTube watch-page import is deliberately off in this profile. The editor generates up to four different clips; the original download saves unedited bytes. Close the terminal or press Ctrl+C to stop the app; the named Docker volume keeps saved videos and settings. Do not run `docker compose down -v` unless you intend to erase that data.
