import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
os.chdir(root)
temp = tempfile.TemporaryDirectory()
for kind, color in [("p", "blue"), ("m", "gray")]:
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color={color}:s=180x320:r=24:d=1",
            "-c:v",
            "libx264",
            f"{temp.name}/test{kind}.mp4",
        ],
        check=True,
    )
env = {
    **os.environ,
    "RAZORPAY_KEY_ID": "",
    "STUDIO_DATA": temp.name,
    "SITE_URL": "http://localhost:3290",
    "DATABASE_URL": "",
}


def run(*cmd):
    return subprocess.check_output(
        [sys.executable, "manage.py", *cmd], env=env, text=True
    ).strip()


server = subprocess.Popen(
    [
        sys.executable,
        "-m",
        "uvicorn",
        "studio:app",
        "--port",
        "3290",
        "--log-level",
        "warning",
    ],
    env=env,
)
try:
    for _ in range(60):
        try:
            urllib.request.urlopen(env["SITE_URL"])
            break
        except OSError:
            time.sleep(0.1)
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = b.new_page()
        page.set_default_timeout(7500)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        assert server.poll() is None
        page.goto(env["SITE_URL"])

        def click(sel):
            page.locator(sel).first.click()

        def fill(**data):
            for k, v in data.items():
                page.locator(f'[name="{k}"]').fill(v)

        for w in [320, 375, 390, 430, 600, 740, 768, 820, 1024, 1280, 1440, 1920]:
            page.set_viewport_size({"width": w, "height": 900})
            page.evaluate("document.fonts.ready")
            assert page.evaluate("document.body.scrollWidth<=innerWidth"), w
            assert page.evaluate(
                "document.querySelector('h1').offsetHeight < 2.5*parseFloat(getComputedStyle(document.querySelector('h1')).fontSize)"
            ), w

        page.set_viewport_size({"width": 390, "height": 844})
        click("#menu")
        click('#nav a[href="#contact"]')
        click("#contact [data-request=contact]")
        fill(
            brand="Alex",
            email="alex@example.com",
            message="Can we discuss a partnership?",
        )
        click("[name=consent]")
        click("#body button")
        contact_ref = page.locator(".ref").inner_text()
        assert "Message received" in page.locator("#title").inner_text()
        assert '"kind": "contact"' in run("show", contact_ref)
        click("#body button")
        for kind in ["call", "support"]:
            click(f"#contact [data-request={kind}]")
            assert page.locator("dialog form").is_visible()
            page.keyboard.press("Escape")
        click("#menu")
        click("#nav a")
        click('.filters button:has-text("Beauty")')
        assert page.locator(".gallery button:visible").count() == 1
        click(".gallery button:visible")
        click("#body button")
        assert "Morning dew" in page.locator("[name=message]").input_value()
        fill(email="buyer@example.com", brand="Shop")
        click("[name=consent]")
        click("#body button")
        ref = page.locator(".ref").inner_text()
        click("#body button")
        assert ref in run("inbox")
        print("Mobile quote", ref)
        click("#next")
        assert "Zest" in page.locator("#feature").inner_text()
        click("#feature")
        page.keyboard.press("Escape")
        for selector in [
            "[data-request=call]",
            "footer [data-request=support]",
            ".offers article:nth-child(2) button",
        ]:
            click(selector)
            fill(
                brand="Shop",
                email="buyer@example.com",
                message="Need support with my project",
            )
            click("[name=consent]")
            click("#body button")
            ref2 = page.locator(".ref").inner_text()
            click("#body button")
            print(run("show", ref2)[:130])
        terms = Path(env["STUDIO_DATA"]) / "terms.txt"
        terms.write_text("Test scope and terms")
        for target in (ref2, ref):
            url = run("quote", target, "10000", "INR", "1", str(terms))
            page.goto("about:blank")
            page.goto(url)
            click("#accept")
            if target == ref2:
                click("#brief")
                fill(
                    product="Speaker",
                    audience="Consumer",
                    assets="Shared privately",
                    claims="None",
                    approver="Owner",
                )
                click("[name=rights]")
                click("#body button")
                page.get_by_text(
                    "Online payments are not enabled.", exact=False
                ).wait_for()
                assert "BRIEF_REVIEW" in run("show", target)
                continue
            run(
                "publish",
                ref,
                "Shop",
                temp.name + "/testp.mp4",
                temp.name + "/testm.mp4",
                "--qc-approved",
            )
            click("#refresh")
            page.locator("video").wait_for()
            for _ in range(50):
                if page.locator("video").evaluate("v=>v.readyState") >= 2:
                    break
                page.wait_for_timeout(100)
            assert page.locator("video").evaluate("v=>v.readyState") >= 2
            click("#approve")
            page.get_by_text("Version approved.").wait_for()
            assert not page.locator("#pay").count()
            page.get_by_text("Online payments are not enabled.", exact=False).wait_for()
            assert not page.locator("#download").count()
        print("Passed. JS errors", errors)
        assert not errors
finally:
    server.terminate()
    server.wait()
    temp.cleanup()
