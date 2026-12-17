"""Bounded Firefox Checkout race harness for EXP-069.

Preparation-safe by default: financial browser actions require both explicit gates.
This harness never loads or prints Stripe API credentials and never replays requests.
"""
from __future__ import annotations
import argparse, asyncio, json, os, re, time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "experiments" / "EXP-069"
DERIVED = EXP / "derived"
TEST_LINK_RE = re.compile(r"^https://buy\.stripe\.com/test_[A-Za-z0-9]+$")
SESSION_RE = re.compile(r"cs_(?:test_)?[A-Za-z0-9]+")
PI_RE = re.compile(r"pi_[A-Za-z0-9]+")


def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_link(url: str) -> str:
    if not isinstance(url, str) or not TEST_LINK_RE.fullmatch(url):
        raise ValueError("payment link must be an exact https://buy.stripe.com/test_... URL")
    return url


def require_execution_gate(args):
    if not args.execute_once:
        raise PermissionError("browser execution requires --execute-once")
    if os.environ.get("TRYSEC_ALLOW_TEST_MODE_BROWSER") != "I_UNDERSTAND":
        raise PermissionError("TRYSEC_ALLOW_TEST_MODE_BROWSER=I_UNDERSTAND is required")
    if not EXP.is_dir():
        raise FileNotFoundError("EXP-069 directory is missing")
    marker = DERIVED / "firefox-race-execution.json"
    if marker.exists():
        raise PermissionError("EXP-069 browser execution marker already exists; refusing repeat")


def overlap(a, b):
    return a["dispatch_monotonic_ns"] <= b["response_monotonic_ns"] and b["dispatch_monotonic_ns"] <= a["response_monotonic_ns"]


def extract_ids(value):
    text = str(value)
    return sorted(set(SESSION_RE.findall(text))), sorted(set(PI_RE.findall(text)))


async def _first(page, selectors):
    for selector in selectors:
        loc = page.locator(selector).first
        if await loc.count() and await loc.is_visible():
            return loc
        for frame in page.frames:
            if frame == page.main_frame:
                continue
            loc = frame.locator(selector).first
            if await loc.count():
                return loc
    return None


async def select_currency(page, currency):
    selectors = {
        "USD": [
            "button:has-text('$1.00')",
            "[role=button]:has-text('$1.00')",
            "[role=radio]:has-text('USD')",
            "button:has-text('USD')",
            "[aria-label*='USD' i]",
            "text=$1.00",
            "text=USD",
        ],
        "ZMW": [
            "button:has-text('ZMW')",
            "[role=button]:has-text('ZMW')",
            "[role=radio]:has-text('ZMW')",
            "[aria-label*='ZMW' i]",
            "text=ZMW",
        ],
    }[currency]
    for _ in range(30):
        option = await _first(page, selectors)
        if option:
            await option.click()
            await page.wait_for_timeout(500)
            return
        await page.wait_for_timeout(500)
    raise RuntimeError(f"{currency} currency option was not available; stopping without submission")


async def fill_checkout(page, post_fill_wait_ms):
    # Standard Checkout fields only; no CAPTCHA, anti-bot, or authentication bypass.
    await select_currency(page, page._trysec_currency)
    email = await _first(page, ["input[type=email]", "input[name=email]"])
    if email:
        await email.fill("trysec-exp069@example.test")
    card = await _first(page, ["input[autocomplete='cc-number']", "input[name='cardNumber']"])
    exp = await _first(page, ["input[autocomplete='cc-exp']", "input[name='cardExpiry']"])
    cvc = await _first(page, ["input[autocomplete='cc-csc']", "input[name='cardCvc']"])
    if not all((card, exp, cvc)):
        raise RuntimeError("standard card fields were not available; stopping without submission")
    await card.fill("4242424242424242")
    await exp.fill("1234")
    await cvc.fill("123")
    zip_code = await _first(page, ["input[autocomplete='postal-code']", "input[name='billingPostalCode']"])
    if zip_code:
        await zip_code.fill("10101")
    if await page.get_by_text(re.compile(r"captcha|verify you are human|rate limit", re.I)).count():
        raise RuntimeError("CAPTCHA, human verification, or rate-limit control detected")
    # Checkout may keep analytics connections open; networkidle is not a
    # reliable readiness signal. Submit readiness is checked separately.
    await page.wait_for_timeout(post_fill_wait_ms)


async def submit_once(page, label, barrier):
    if await page.get_by_text(re.compile(r"captcha|verify you are human|rate limit|authentication required", re.I)).count():
        raise RuntimeError(f"{label}: security/control challenge detected")
    button = await _first(page, [
        "button:has-text('Pay')",
        "button:has-text('Complete')",
        "button[type=submit]",
    ])
    if not button:
        raise RuntimeError(f"{label}: final Checkout submit button not found")
    if not await button.is_enabled():
        raise RuntimeError(f"{label}: final Checkout submit button is disabled")
    await barrier.wait()
    dispatch_ns = time.monotonic_ns()
    dispatch_utc = now()
    await button.click()
    response_ns = time.monotonic_ns()
    await page.wait_for_timeout(5000)
    sessions, intents = extract_ids(page.url)
    return {
        "label": label,
        "dispatch_utc": dispatch_utc,
        "dispatch_monotonic_ns": dispatch_ns,
        "response_utc": now(),
        "response_monotonic_ns": response_ns,
        "url_host": urlparse(page.url).netloc,
        "session_ids_observed": sessions,
        "payment_intent_ids_observed": intents,
        "payment_status_observation": "browser_result_requires_read_only_reconciliation",
    }


async def run(args):
    validate_link(args.payment_link_url)
    if args.inspect_pair_ui:
        return await inspect_pair_ui(args)
    if args.inspect_ui:
        return await inspect_ui(args)
    if args.diagnose_only:
        return await diagnose(args)
    require_execution_gate(args)
    if args.accept_proxy_cert_errors and not args.proxy_server:
        raise ValueError("--accept-proxy-cert-errors requires --proxy-server")
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is required; install it and Firefox before execution") from exc

    events = []
    async with async_playwright() as pw:
        browser_args = {"headless": False}
        if args.proxy_server:
            browser_args["proxy"] = {"server": args.proxy_server}
        if args.firefox_executable:
            browser_args["executable_path"] = args.firefox_executable
        browser = await pw.firefox.launch(**browser_args)
        try:
            contexts = [
                await browser.new_context(ignore_https_errors=args.accept_proxy_cert_errors),
                await browser.new_context(ignore_https_errors=args.accept_proxy_cert_errors),
            ]
            pages = [await c.new_page() for c in contexts]
            for page in pages:
                page._trysec_currency = args.currency
            for page, label in zip(pages, ("A", "B")):
                page.on("response", lambda response, label=label: events.append({
                    "label": label, "url_host": urlparse(response.url).netloc,
                    "status": response.status,
                    "observed_utc": now(),
                }))
            try:
                await asyncio.gather(*(
                    p.goto(
                        args.payment_link_url,
                        wait_until="domcontentloaded",
                        timeout=args.navigation_timeout_ms,
                    ) for p in pages
                ))
            except Exception as exc:
                DERIVED.mkdir(parents=True, exist_ok=True)
                failure = {
                    "experiment_id": "EXP-069",
                    "failure_stage": "navigation",
                    "error_type": type(exc).__name__,
                    "error_message": str(exc),
                    "payment_link_host": urlparse(args.payment_link_url).netloc,
                    "browser": "firefox",
                    "created_at": now(),
                    "financial_submission_started": False,
                    "retry_required": False,
                }
                (DERIVED / "firefox-race-navigation-failure.json").write_text(
                    json.dumps(failure, indent=2) + "\n"
                )
                raise
            await asyncio.gather(*(
                fill_checkout(p, args.post_fill_wait_ms) for p in pages
            ))
            barrier = asyncio.Barrier(2)
            results = await asyncio.gather(
                submit_once(pages[0], "A", barrier),
                submit_once(pages[1], "B", barrier),
            )
            for result in results:
                result["response_events"] = [e for e in events if e["label"] == result["label"]]
            result = {
                "experiment_id": "EXP-069",
                "payment_link_url_host": urlparse(args.payment_link_url).netloc,
                "payment_link_id": args.payment_link_id,
                "currency": args.currency,
                "browser": "firefox",
                "pair_count": 1,
                "automatic_retries": False,
                "results": results,
                "dispatch_intervals_overlap": overlap(results[0], results[1]),
                "overlap_note": "Client timing overlap does not establish simultaneous server execution.",
                "reconciliation_required": True,
                "created_at": now(),
            }
            DERIVED.mkdir(parents=True, exist_ok=True)
            (DERIVED / "firefox-race-execution.json").write_text(json.dumps(result, indent=2) + "\n")
            print(json.dumps(result, sort_keys=True))
        finally:
            await browser.close()


async def inspect_pair_ui(args):
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is required; install it and Firefox before inspection") from exc
    if args.accept_proxy_cert_errors and not args.proxy_server:
        raise ValueError("--accept-proxy-cert-errors requires --proxy-server")
    async with async_playwright() as pw:
        browser_args = {"headless": False}
        if args.proxy_server:
            browser_args["proxy"] = {"server": args.proxy_server}
        if args.firefox_executable:
            browser_args["executable_path"] = args.firefox_executable
        browser = await pw.firefox.launch(**browser_args)
        try:
            contexts = [
                await browser.new_context(ignore_https_errors=args.accept_proxy_cert_errors),
                await browser.new_context(ignore_https_errors=args.accept_proxy_cert_errors),
            ]
            pages = [await context.new_page() for context in contexts]
            page_diagnostics = [[] for _ in pages]
            for index, page in enumerate(pages):
                page.on("console", lambda message, index=index: page_diagnostics[index].append({
                    "kind": "console",
                    "type": message.type,
                    "text": message.text[:240],
                }))
                page.on("pageerror", lambda error, index=index: page_diagnostics[index].append({
                    "kind": "pageerror",
                    "type": type(error).__name__,
                    "text": str(error)[:240],
                }))
                page.on("requestfailed", lambda request, index=index: page_diagnostics[index].append({
                    "kind": "requestfailed",
                    "url_host": urlparse(request.url).netloc,
                    "url_path": urlparse(request.url).path[:120],
                    "failure": (request.failure or "unknown")[:160],
                }))
            await asyncio.gather(*(
                page.goto(
                    args.payment_link_url,
                    wait_until="domcontentloaded",
                    timeout=args.navigation_timeout_ms,
                ) for page in pages
            ))
            await asyncio.gather(*(page.wait_for_timeout(args.ui_wait_ms) for page in pages))
            results=[]
            for index, page in enumerate(pages, start=1):
                counts={}
                for name, selector in {
                    "USD": "text=USD",
                    "dollar_amount": "text=$1.00",
                    "ZMW": "text=ZMW",
                    "pay_button": "button:has-text('Pay')",
                }.items():
                    total=visible=0
                    for frame in page.frames:
                        loc=frame.locator(selector)
                        count=await loc.count()
                        total += count
                        for i in range(min(count, 10)):
                            try:
                                if await loc.nth(i).is_visible():
                                    visible += 1
                            except Exception:
                                pass
                    counts[name]={"count":total,"visible_count":visible}
                results.append({
                    "context": index,
                    "url_host": urlparse(page.url).netloc,
                    "url_path": urlparse(page.url).path[:120],
                    "candidates": counts,
                    "diagnostics": page_diagnostics[index-1][:40],
                    "financial_submission_started": False,
                })
            result={
                "experiment_id":"EXP-069",
                "mode":"inspect_pair_ui",
                "payment_link_host":urlparse(args.payment_link_url).netloc,
                "browser":"firefox",
                "wait_ms":args.ui_wait_ms,
                "contexts":results,
                "financial_submission_started":False,
                "created_at":now(),
            }
            DERIVED.mkdir(parents=True, exist_ok=True)
            (DERIVED / "firefox-pair-ui-diagnostic.json").write_text(json.dumps(result, indent=2)+"\n")
            print(json.dumps(result, sort_keys=True))
        finally:
            await browser.close()


async def inspect_ui(args):
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is required; install it and Firefox before inspection") from exc
    if args.accept_proxy_cert_errors and not args.proxy_server:
        raise ValueError("--accept-proxy-cert-errors requires --proxy-server")
    async with async_playwright() as pw:
        browser_args = {"headless": False}
        if args.proxy_server:
            browser_args["proxy"] = {"server": args.proxy_server}
        if args.firefox_executable:
            browser_args["executable_path"] = args.firefox_executable
        browser = await pw.firefox.launch(**browser_args)
        try:
            context = await browser.new_context(
                ignore_https_errors=args.accept_proxy_cert_errors
            )
            page = await context.new_page()
            await page.goto(
                args.payment_link_url,
                wait_until="domcontentloaded",
                timeout=args.navigation_timeout_ms,
            )
            await page.wait_for_timeout(args.ui_wait_ms)
            frames = []
            for frame in page.frames:
                try:
                    body = await frame.locator("body").inner_text(timeout=3000)
                except Exception:
                    body = ""
                lines = [
                    line.strip()[:120]
                    for line in body.splitlines()
                    if line.strip() and re.search(r"USD|ZMW|\$|currency|amount", line, re.I)
                ][:30]
                frames.append({
                    "url_host": urlparse(frame.url).netloc,
                    "url_path": urlparse(frame.url).path[:120],
                    "currency_related_text": lines,
                })
            candidates = {}
            for name, selector in {
                "usd_text": "text=USD",
                "dollar_amount": "text=$1.00",
                "usd_button": "button:has-text('USD')",
                "usd_radio": "[role=radio]:has-text('USD')",
                "usd_aria": "[aria-label*='USD' i]",
                "zmw_text": "text=ZMW",
            }.items():
                total = 0
                visible = 0
                for frame in page.frames:
                    loc = frame.locator(selector)
                    count = await loc.count()
                    total += count
                    for i in range(min(count, 10)):
                        try:
                            if await loc.nth(i).is_visible():
                                visible += 1
                        except Exception:
                            pass
                candidates[name] = {"count": total, "visible_count": visible}
            result = {
                "experiment_id": "EXP-069",
                "mode": "inspect_ui",
                "payment_link_host": urlparse(args.payment_link_url).netloc,
                "browser": "firefox",
                "wait_ms": args.ui_wait_ms,
                "frames": frames,
                "currency_candidates": candidates,
                "financial_submission_started": False,
                "created_at": now(),
            }
            DERIVED.mkdir(parents=True, exist_ok=True)
            (DERIVED / "firefox-ui-diagnostic.json").write_text(
                json.dumps(result, indent=2) + "\n"
            )
            print(json.dumps(result, sort_keys=True))
        finally:
            await browser.close()


async def diagnose(args):
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is required; install it and Firefox before diagnosis") from exc
    if args.accept_proxy_cert_errors and not args.proxy_server:
        raise ValueError("--accept-proxy-cert-errors requires --proxy-server")
    events = []
    async with async_playwright() as pw:
        browser_args = {"headless": False}
        if args.proxy_server:
            browser_args["proxy"] = {"server": args.proxy_server}
        if args.firefox_executable:
            browser_args["executable_path"] = args.firefox_executable
        browser = await pw.firefox.launch(**browser_args)
        try:
            context = await browser.new_context(
                ignore_https_errors=args.accept_proxy_cert_errors
            )
            page = await context.new_page()
            page.on("response", lambda response: events.append({
                "url_host": urlparse(response.url).netloc,
                "status": response.status,
                "observed_utc": now(),
            }))
            try:
                await page.goto(
                    args.payment_link_url,
                    wait_until="domcontentloaded",
                    timeout=args.navigation_timeout_ms,
                )
                result = {
                    "experiment_id": "EXP-069",
                    "mode": "diagnose_only",
                    "payment_link_host": urlparse(args.payment_link_url).netloc,
                    "browser": "firefox",
                    "responses": events,
                    "financial_submission_started": False,
                    "created_at": now(),
                }
            except Exception as exc:
                result = {
                    "experiment_id": "EXP-069",
                    "mode": "diagnose_only",
                    "failure_stage": "navigation",
                    "error_type": type(exc).__name__,
                    "error_message": str(exc),
                    "payment_link_host": urlparse(args.payment_link_url).netloc,
                    "browser": "firefox",
                    "responses": events,
                    "financial_submission_started": False,
                    "created_at": now(),
                }
            DERIVED.mkdir(parents=True, exist_ok=True)
            (DERIVED / "firefox-race-diagnostic.json").write_text(
                json.dumps(result, indent=2) + "\n"
            )
            print(json.dumps(result, sort_keys=True))
        finally:
            await browser.close()


def main(argv=None):
    p = argparse.ArgumentParser(prog="payment-link-race-firefox")
    p.add_argument("--payment-link-url", required=True)
    p.add_argument("--payment-link-id", required=True)
    p.add_argument("--currency", choices=("USD", "ZMW"), default="USD")
    p.add_argument("--proxy-server")
    p.add_argument("--firefox-executable")
    p.add_argument("--navigation-timeout-ms", type=int, default=90000)
    p.add_argument("--accept-proxy-cert-errors", action="store_true")
    p.add_argument("--diagnose-only", action="store_true")
    p.add_argument("--inspect-ui", action="store_true")
    p.add_argument("--inspect-pair-ui", action="store_true")
    p.add_argument("--ui-wait-ms", type=int, default=8000)
    p.add_argument("--post-fill-wait-ms", type=int, default=5000)
    p.add_argument("--execute-once", action="store_true")
    args = p.parse_args(argv)
    validate_link(args.payment_link_url)
    if not args.payment_link_id.startswith("plink_"):
        raise ValueError("payment link ID must start with plink_")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
