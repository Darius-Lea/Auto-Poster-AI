"""Exercise the real mobile UI, renderer, and optional network importer.

Only the app's local test credentials and a fresh temp DB are used.
Use an authorized source with clear speech and at least one minute of content.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]


def run(args):
    source = Path(args.file).resolve(strict=True)
    artifacts = Path(args.output).resolve()
    artifacts.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="clip-real-") as tmp:
        env = {k: v for k, v in os.environ.items()
               if k in {"PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "PLAYWRIGHT_BROWSERS_PATH",
                        "AUTOPOST_CLIP_MODEL_CACHE", "AUTOPOST_CLIP_MODEL", "AUTOPOST_CLIP_CPU_THREADS",
                        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
                        "http_proxy", "https_proxy", "all_proxy", "no_proxy"}}
        password = secrets.token_urlsafe(24)
        env.update(AUTOPOST_WEB_DB=tmp + "/fresh.sqlite", AUTOPOST_CLIP_DATA_DIR=tmp + "/clips",
                   AUTOPOST_WEB_SECRET=secrets.token_urlsafe(32), AUTOPOST_APP_PASSWORD=password,
                   AUTOPOST_CLIP_ENABLED="true", AUTOPOST_PREVIEW_MODE="false",
                   AUTOPOST_CUSTOMER_SIGNUP_ENABLED="true", AUTOPOST_COOKIE_SECURE="false",
                   AUTOPOST_PUBLIC_LANDING="false", AUTOPOST_REQUIRE_PAYMENT="false",
                   AUTOPOST_YOUTUBE_IMPORT_ENABLED="false", PYTHONUNBUFFERED="1")
        server_code = """
from app_mvp_wsgi import app
from werkzeug.serving import make_server
server=make_server('127.0.0.1',0,app,threaded=True)
print(server.server_port,flush=True)
server.serve_forever()
"""
        with (Path(tmp)/"server.log").open("w") as log:
            server = subprocess.Popen([sys.executable, "-c", server_code], cwd=ROOT,
                                      env=env, stdout=subprocess.PIPE, stderr=log, text=True)
            try:
                port = server.stdout.readline().strip()
                if not port.isdigit():
                    raise RuntimeError("Isolated server could not start: " + (Path(tmp)/"server.log").read_text()[-1800:])
                origin = "http://127.0.0.1:" + port
                with sync_playwright() as playwright:
                    executable = shutil.which("chromium")
                    browser = playwright.chromium.launch(**({"executable_path": executable} if executable else {}))
                    context = browser.new_context(viewport={"width":390, "height":844},
                                                  permissions=["clipboard-read", "clipboard-write"])
                    other = browser.new_context(viewport={"width":390, "height":844})
                    def signup(ctx, name):
                        tab = ctx.new_page()
                        tab.goto(origin + "/account?mode=register&next=clips")
                        tab.get_by_label("Your name", exact=True).fill(name)
                        email = name.lower() + "@example.test"
                        tab.get_by_label("Email", exact=True).fill(email)
                        tab.get_by_label("Password", exact=True).fill(secrets.token_urlsafe(24))
                        tab.get_by_role("button", name="Create account and continue").click()
                        tab.wait_for_url(origin + "/clips")
                        # Only email delivery is stubbed, in the disposable local test database.
                        with sqlite3.connect(env["AUTOPOST_WEB_DB"]) as db:
                            assert db.execute("UPDATE customer_accounts SET email_verified=1 WHERE email=?", (email,)).rowcount == 1
                        tab.reload()
                        return tab
                    tab_b = signup(other, "BetaQA")
                    signup(context, "AlphaQA").close()
                    page = context.new_page()
                    page.goto(origin + "/clips")
                    assert page.locator("#clip-submit").is_enabled(), page.locator("main").inner_text()[:700]
                    if args.url:
                        assert page.locator("#clip-original").is_enabled(), "Direct importer is disabled on this host"
                        page.evaluate("(source) => navigator.clipboard.writeText(source)", args.url)
                        page.locator("#clip-video-url").click()
                        page.keyboard.press("Control+V")
                        assert page.locator("#clip-video-url").input_value() == args.url
                    else:
                        page.locator("#clip-source-mode").select_option("upload")
                        page.locator('input[name="video"]').set_input_files(source)
                    page.locator('input[name="permission_confirmed"]').check()
                    assert page.locator("#clip-count").input_value() == "4"
                    with page.expect_response(lambda r: r.url == origin + "/clips/jobs" and r.request.method == "POST") as queued:
                        page.locator("#clip-submit").click()
                    assert queued.value.status == 202, queued.value.text()
                    batch_id = queued.value.json()["job"]["id"]

                    def ready(identifier, status, ctx=context, max_seconds=1200):
                        deadline = time.monotonic() + max_seconds
                        previous = None
                        while time.monotonic() < deadline:
                            jobs = ctx.request.get(origin + "/clips/jobs").json()["jobs"]
                            job = next(j for j in jobs if j["id"] == identifier)
                            if previous != job["status"]:
                                print(f"Studio job: {job['status']}", flush=True)
                            previous = job["status"]
                            assert previous != "failed", job.get("error")
                            if previous == status:
                                return job
                            page.wait_for_timeout(2500)
                        raise TimeoutError(f"Studio job did not finish: {previous}")

                    if args.url:
                        ready(batch_id, "rendering", max_seconds=240)
                        page.close()
                        started = time.monotonic()
                        tab_b.locator("#clip-video-url").fill(args.url)
                        tab_b.locator('input[name="permission_confirmed"]').check()
                        with tab_b.expect_response(origin + "/clips/originals") as queued_original:
                            tab_b.locator("#clip-original").click()
                        assert queued_original.value.status == 202, queued_original.value.text()
                        original_id = queued_original.value.json()["job"]["id"]
                        page = context.new_page()
                        page.goto(origin + "/clips")
                        assert any(j["id"] == batch_id for j in context.request.get(origin + "/clips/jobs").json()["jobs"])
                        original = ready(original_id, "original_ready", ctx=other, max_seconds=180)
                        response = other.request.get(origin + original["downloads"]["original"])
                        assert response.ok and "attachment" in response.headers["content-disposition"]
                        assert hashlib.sha256(response.body()).digest() == hashlib.sha256(source.read_bytes()).digest()
                        assert context.request.get(origin + original["downloads"]["original"]).status == 404
                        still_rendering = next(j for j in context.request.get(origin + "/clips/jobs").json()["jobs"] if j["id"] == batch_id)
                        assert still_rendering["status"] == "rendering", still_rendering["status"]
                        print(f"original_during_render_seconds={time.monotonic()-started:.2f}", flush=True)
                    result = ready(batch_id, "ready")
                    assert len(result["variants"]) == 4, f"Only {len(result['variants'])} passed quality checks"
                    windows, hashes = [], set()
                    for option in result["variants"]:
                        urls = option["downloads"]
                        outfile = artifacts / f"clip-{option['number']}.mp4"
                        for kind, target in (("mp4", outfile), ("srt", outfile.with_suffix(".srt"))):
                            reply = context.request.get(origin + urls[kind])
                            assert reply.ok, reply.status
                            target.write_bytes(reply.body())
                        probe = subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
                                                         "-of", "json", str(outfile)], text=True)
                        streams = json.loads(probe)["streams"]
                        assert any(s["codec_type"] == "audio" for s in streams)
                        assert any(s["codec_type"] == "video" and s["width"] == 1080 and s["height"] == 1920 for s in streams)
                        assert "-->" in outfile.with_suffix(".srt").read_text()
                        hashes.add(hashlib.sha256(outfile.read_bytes()).hexdigest())
                        assert context.request.get(origin + urls["mp4"]).headers["cache-control"] == "no-store"
                        moment = option["summary"]["moment"]
                        windows.append((moment["start"], moment["end"]))
                    windows.sort()
                    assert len(hashes) == 4
                    assert all(first[1] <= second[0] for first, second in zip(windows, windows[1:])), windows
                    page.reload()
                    page.locator("#clip-jobs video").first.wait_for()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                    page.screenshot(path=str(artifacts / "mobile-result.png"), full_page=True)
                    picker = page.get_by_label("Choose a clip to watch", exact=True)
                    preview = page.locator("#clip-jobs video").first
                    for option in result["variants"]:
                        number = str(option["number"])
                        picker.select_option(number)
                        assert preview.get_attribute("src") == option["downloads"]["mp4"]
                        preview.evaluate("video => { video.muted = true; return video.play(); }", timeout=20000)
                        page.wait_for_function("document.querySelector('#clip-jobs video').currentTime > 0.25", timeout=15000)
                        preview.evaluate("video => video.pause()")
                    saved = page.get_by_role("link", name="Download this video", exact=True)
                    with page.expect_download(timeout=35000) as last_clip:
                        saved.click()
                    assert hashlib.sha256(last_clip.value.path().read_bytes()).digest() == hashlib.sha256((artifacts/"clip-4.mp4").read_bytes()).digest()
                    print("PASS: four distinct clips played and saved; separate original did not wait for the render", flush=True)
                    browser.close()
            finally:
                server.terminate()
                server.wait(timeout=12)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--url", help="Public direct MP4/WebM URL corresponding to --file")
    run(parser.parse_args())
