"""Bounded two-Firefox Checkout race harness for EXP-069.

Preparation-safe by default. Financial browser actions require explicit gates.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "experiments" / "EXP-069"
DERIVED = EXP / "derived"
LINK_RE = re.compile(r"^https://buy\.stripe\.com/test_[A-Za-z0-9]+$")


def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_link(url):
    if not LINK_RE.fullmatch(url):
        raise ValueError("payment link must be an exact https://buy.stripe.com/test_... URL")
    return url


def require_gate(args):
    if not args.execute_once:
        raise PermissionError("execution requires --execute-once")
    if os.environ.get("TRYSEC_ALLOW_TEST_MODE_BROWSER") != "I_UNDERSTAND":
        raise PermissionError("TRYSEC_ALLOW_TEST_MODE_BROWSER=I_UNDERSTAND is required")
    marker = DERIVED / "firefox-race-execution.json"
    if marker.exists():
        raise PermissionError("EXP-069 execution marker exists; refusing repeat")


def overlap(a, b):
    return a["dispatch_monotonic_ns"] <= b["completion_monotonic_ns"] and b["dispatch_monotonic_ns"] <= a["completion_monotonic_ns"]


def make_driver(args):
    try:
        from selenium import webdriver
        from selenium.webdriver.firefox.options import Options
        from selenium.webdriver.firefox.service import Service
    except ImportError as exc:
        raise RuntimeError("Selenium is required") from exc
    options = Options()
    # Stripe Checkout keeps background connections open; do not wait for every
    # resource before the explicit UI readiness checks below.
    options.page_load_strategy = args.page_load_strategy
    options.accept_insecure_certs = bool(args.accept_proxy_cert_errors)
    if args.proxy_server:
        parsed = urlparse(args.proxy_server)
        if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("proxy server must be local")
        from selenium.webdriver.common.proxy import Proxy, ProxyType
        proxy = Proxy()
        proxy.proxy_type = ProxyType.MANUAL
        proxy.http_proxy = f"{parsed.hostname}:{parsed.port or 8080}"
        proxy.ssl_proxy = f"{parsed.hostname}:{parsed.port or 8080}"
        options.proxy = proxy
    return webdriver.Firefox(service=Service(args.geckodriver), options=options)


def find_visible(driver, locators):
    from selenium.common.exceptions import (
        NoSuchElementException,
        NoSuchShadowRootException,
        StaleElementReferenceException,
    )
    from selenium.webdriver.common.by import By

    def search_scope(scope, depth=0):
        for by, value in locators:
            try:
                element = scope.find_element(by, value)
                if element.is_displayed():
                    return element
            except (NoSuchElementException, StaleElementReferenceException):
                pass
        if depth >= 6:
            return None
        try:
            hosts = scope.find_elements(By.CSS_SELECTOR, "*")
        except Exception:
            hosts = []
        for host in hosts[:250]:
            try:
                shadow = host.shadow_root
                if not shadow:
                    continue
                element = search_scope(shadow, depth + 1)
                if element:
                    return element
            except (NoSuchElementException, NoSuchShadowRootException, StaleElementReferenceException):
                pass
        if scope is driver:
            for frame in driver.find_elements(By.TAG_NAME, "iframe"):
                try:
                    driver.switch_to.frame(frame)
                    element = search_scope(driver, depth + 1)
                    if element:
                        return element
                    driver.switch_to.parent_frame()
                except StaleElementReferenceException:
                    try:
                        driver.switch_to.parent_frame()
                    except Exception:
                        pass
        return None

    driver.switch_to.default_content()
    return search_scope(driver)


def fill_checkout(driver, currency, timeout):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait

    wait = WebDriverWait(driver, timeout)
    currency_locators = {
        "ZMW": [(By.XPATH, "//*[contains(normalize-space(text()),'ZMW')]")],
        "USD": [(By.XPATH, "//*[contains(normalize-space(text()),'$1.00') or contains(normalize-space(text()),'USD')]")],
    }[currency]
    option = wait.until(lambda d: find_visible(d, currency_locators))
    option.click()
    email = wait.until(lambda d: find_visible(d, [(By.CSS_SELECTOR, "input[type=email]"), (By.NAME, "email")]))
    email.clear()
    email.send_keys("trysec-exp069@example.test")
    fields = [
        ([(By.CSS_SELECTOR, "input[autocomplete='cc-number']"), (By.NAME, "cardNumber")], "4242424242424242"),
        ([(By.CSS_SELECTOR, "input[autocomplete='cc-exp']"), (By.NAME, "cardExpiry")], "1234"),
        ([(By.CSS_SELECTOR, "input[autocomplete='cc-csc']"), (By.NAME, "cardCvc")], "123"),
    ]
    for locators, value in fields:
        field = wait.until(lambda d, locators=locators: find_visible(d, locators))
        field.clear()
        field.send_keys(value)
    if re.search(r"captcha|verify you are human|rate limit|authentication required", driver.page_source, re.I):
        raise RuntimeError("security or rate-limit control detected")
    pay = wait.until(lambda d: find_visible(d, [(By.XPATH, "//button[contains(normalize-space(.),'Pay')]")]))
    if not pay.is_enabled():
        raise RuntimeError("Pay button is disabled")


def submit(driver, label, barrier):
    dispatch_ns = completion_ns = None
    barrier.wait()
    dispatch_ns = time.monotonic_ns()
    dispatch_utc = now()
    from selenium.webdriver.common.by import By
    button = find_visible(driver, [(By.XPATH, "//button[contains(normalize-space(.),'Pay')]")])
    if not button:
        raise RuntimeError(f"{label}: Pay button unavailable")
    button.click()
    completion_ns = time.monotonic_ns()
    return {
        "label": label,
        "dispatch_utc": dispatch_utc,
        "dispatch_monotonic_ns": dispatch_ns,
        "completion_utc": now(),
        "completion_monotonic_ns": completion_ns,
        "url_host": urlparse(driver.current_url).netloc,
        "payment_status_observation": "requires_read_only_reconciliation",
    }


def run(args):
    validate_link(args.payment_link_url)
    require_gate(args)
    drivers = [make_driver(args), make_driver(args)]
    try:
        for driver in drivers:
            driver.set_page_load_timeout(args.navigation_timeout)
            driver.get(args.payment_link_url)
        for driver in drivers:
            fill_checkout(driver, args.currency, args.ui_timeout)
        barrier = threading.Barrier(2)
        results = [None, None]
        errors = []

        def worker(index):
            try:
                results[index] = submit(drivers[index], chr(65 + index), barrier)
            except Exception as exc:
                errors.append(f"context-{index + 1}: {type(exc).__name__}: {exc}")

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        if errors or any(result is None for result in results):
            raise RuntimeError("; ".join(errors) or "incomplete synchronized pair")
        result = {
            "experiment_id": "EXP-069",
            "payment_link_id": args.payment_link_id,
            "payment_link_url_host": urlparse(args.payment_link_url).netloc,
            "browser": "firefox-selenium",
            "currency": args.currency,
            "pair_count": 1,
            "automatic_retries": False,
            "results": results,
            "dispatch_intervals_overlap": overlap(results[0], results[1]),
            "overlap_note": "Client overlap does not prove server simultaneity.",
            "reconciliation_required": True,
            "created_at": now(),
        }
        DERIVED.mkdir(parents=True, exist_ok=True)
        (DERIVED / "firefox-race-execution.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, sort_keys=True))
    finally:
        for driver in drivers:
            driver.quit()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="payment-link-race-selenium")
    parser.add_argument("--payment-link-url", required=True)
    parser.add_argument("--payment-link-id", required=True)
    parser.add_argument("--currency", choices=("USD", "ZMW"), required=True)
    parser.add_argument("--proxy-server")
    parser.add_argument("--geckodriver", default="/snap/bin/geckodriver")
    parser.add_argument("--accept-proxy-cert-errors", action="store_true")
    parser.add_argument("--navigation-timeout", type=int, default=120)
    parser.add_argument("--ui-timeout", type=int, default=60)
    parser.add_argument("--page-load-strategy", choices=("normal", "eager", "none"), default="eager")
    parser.add_argument("--execute-once", action="store_true")
    args = parser.parse_args(argv)
    if not args.payment_link_id.startswith("plink_"):
        raise ValueError("payment link ID must start with plink_")
    run(args)


if __name__ == "__main__":
    main()
