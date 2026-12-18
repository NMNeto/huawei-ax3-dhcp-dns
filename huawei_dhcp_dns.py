#!/usr/bin/env python3
"""
huawei_dhcp_dns.py

Change the DNS servers that a Huawei WiFi AX3 router hands out via DHCP
(the LAN DHCP DNS servers), even though the router's web interface does not
show those fields.

Tested on: HUAWEI WiFi AX3 (WS7200-20), firmware 11.0.5.x.
Uses only the Python 3 standard library - no pip install needed.

Usage:
    python3 huawei_dhcp_dns.py                 # interactive mode (easiest)
    python3 huawei_dhcp_dns.py --show          # only show current DNS
    python3 huawei_dhcp_dns.py --set 1.1.1.1 1.0.0.1
    python3 huawei_dhcp_dns.py --set 1.1.1.1 1.0.0.1 --dry-run
    python3 huawei_dhcp_dns.py --set 1.1.1.1 1.0.0.1 --yes
"""

import argparse
import getpass
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import ssl
import sys
from datetime import datetime
from http.cookiejar import CookieJar
from urllib import error, request

DEFAULT_ROUTER = "192.168.3.1"
DEFAULT_USERNAME = "admin"


class RouterError(Exception):
    pass


class HuaweiRouter:
    def __init__(self, router, use_https=False, debug=False, timeout=15):
        self.router = router
        self.scheme = "https" if use_https else "http"
        self.base_url = "%s://%s" % (self.scheme, router)
        self.debug = debug
        self.timeout = timeout
        self.csrf = None

        self.cookies = CookieJar()
        handlers = [request.HTTPCookieProcessor(self.cookies)]
        if use_https:
            handlers.append(request.HTTPSHandler(context=ssl._create_unverified_context()))
        self.opener = request.build_opener(*handlers)

    def _log(self, *args):
        if self.debug:
            print("[debug]", *args, file=sys.stderr)

    def _request(self, method, path, payload=None, referer_path="/html/index.html"):
        url = self.base_url + path
        data = None
        headers = {
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
            "_ResponseFormat": "JSON",
            "Origin": self.base_url,
            "Referer": self.base_url + referer_path,
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        }
        if payload is not None:
            data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        req = request.Request(url, data=data, headers=headers, method=method)
        self._log(method, url)
        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                raw = resp.read()
                status = resp.status
        except error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            raise RouterError("HTTP %s from %s: %s" % (exc.code, path, body[:300]))
        except error.URLError as exc:
            raise RouterError(
                "Could not reach the router at %s (%s).\n"
                "Check that you are connected to the router's network and that the IP is correct."
                % (self.base_url, exc.reason)
            )

        text = raw.decode("utf-8", "replace")
        self._log("response", status, text[:300])
        try:
            return json.loads(text)
        except ValueError:
            raise RouterError("Router returned a non-JSON response for %s: %s" % (path, text[:200]))

    def fetch_csrf(self):
        """Load the login page and read the CSRF tokens from its <meta> tags."""
        url = self.base_url + "/html/index.html"
        req = request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        })
        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                html = resp.read().decode("utf-8", "replace")
        except error.HTTPError as exc:
            raise RouterError("Could not load router page (HTTP %s)." % exc.code)
        except error.URLError as exc:
            raise RouterError(
                "Could not reach the router at %s (%s).\n"
                "Check that you are connected to the router's network and that the IP is correct."
                % (self.base_url, exc.reason)
            )

        def grab(name):
            m = re.search(
                r'<meta[^>]+name=["\']%s["\'][^>]+content=["\']([^"\']+)["\']' % re.escape(name),
                html, re.I,
            )
            if not m:
                m = re.search(
                    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']%s["\']' % re.escape(name),
                    html, re.I,
                )
            return m.group(1) if m else None

        csrf_param = grab("csrf_param")
        csrf_token = grab("csrf_token")
        if not csrf_param or not csrf_token:
            raise RouterError("Could not find CSRF tokens on the router login page.")
        self.csrf = {"csrf_param": csrf_param, "csrf_token": csrf_token}

    def post_data(self, endpoint, data_obj):
        if not self.csrf:
            self.fetch_csrf()
        body = {"data": data_obj, "csrf": self.csrf}
        resp = self._request("POST", "/api/" + endpoint, body)
        if isinstance(resp, dict) and resp.get("csrf_param") and resp.get("csrf_token"):
            self.csrf = {"csrf_param": resp["csrf_param"], "csrf_token": resp["csrf_token"]}
        return resp

    def login(self, username, password):
        """Log in using the firmware's SCRAM-SHA256 flow."""
        self.fetch_csrf()

        first_nonce = secrets.token_hex(32)
        resp = self.post_data("system/user_login_nonce",
                              {"username": username, "firstnonce": first_nonce})
        if resp.get("err") != 0:
            raise RouterError("Login step 1 failed: %s" % _error_text(resp))

        salt = bytes.fromhex(resp["salt"])
        iterations = int(resp["iterations"])
        server_nonce = resp["servernonce"]

        salted_password = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, iterations, dklen=32
        )
        # Huawei's CryptoJS SCRAM calls HmacSHA256(message, key) with the
        # arguments swapped compared to standard SCRAM. We replicate the
        # router's exact computation so the proof matches.
        # clientKey = HMAC(key="Client Key", msg=saltedPassword)
        client_key = hmac.new(b"Client Key", salted_password, hashlib.sha256).digest()
        stored_key = hashlib.sha256(client_key).digest()
        auth_message = ("%s,%s,%s" % (first_nonce, server_nonce, server_nonce)).encode("utf-8")
        # signature = HMAC(key=authMessage, msg=storedKey)
        client_signature = hmac.new(auth_message, stored_key, hashlib.sha256).digest()
        client_proof = bytes(a ^ b for a, b in zip(client_key, client_signature)).hex()

        resp2 = self.post_data("system/user_login_proof",
                               {"clientproof": client_proof, "finalnonce": server_nonce})
        if resp2.get("err") != 0:
            raise RouterError("Login failed: %s" % _error_text(resp2))

        # serverKey = HMAC(key="Server Key", msg=saltedPassword)
        server_key = hmac.new(b"Server Key", salted_password, hashlib.sha256).digest()
        expected_server_sig = hmac.new(auth_message, server_key, hashlib.sha256).hexdigest()
        got_server_sig = resp2.get("serversignature", "")
        if got_server_sig and got_server_sig.lower() != expected_server_sig.lower():
            raise RouterError("Login failed: router signature verification did not match.")

    def get_lan_server(self):
        resp = self._request("GET", "/api/ntwk/lan_server")
        if not isinstance(resp, dict) or "DNSServerone" not in resp:
            raise RouterError("Unexpected lan_server response: %s" % str(resp)[:300])
        return resp

    def set_lan_server(self, lan_server):
        resp = self.post_data("ntwk/lan_server", lan_server)
        errcode = resp.get("errcode", resp.get("err"))
        if errcode not in (0, "0", None):
            raise RouterError("Router refused the change: %s" % _error_text(resp))
        return resp


def _error_text(resp):
    """Turn a router error object into a readable message."""
    if not isinstance(resp, dict):
        return str(resp)
    if resp.get("errorCategory") == "user_pass_err":
        return "wrong router admin password (too many wrong attempts can temporarily lock login)."
    parts = []
    for key in ("errorCategory", "errmsg", "errcode", "err"):
        if key in resp and resp[key] not in (None, "", 0, "0"):
            parts.append("%s=%s" % (key, resp[key]))
    if resp.get("waitTime") or resp.get("count"):
        parts.append("waitTime=%s count=%s" % (resp.get("waitTime"), resp.get("count")))
    return ", ".join(parts) if parts else json.dumps(resp)[:300]


def validate_router_ip(value):
    value = (value or "").strip()
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        raise ValueError("Router IP must be a valid IPv4 address, for example %s" % DEFAULT_ROUTER)
    if ip.version != 4:
        raise ValueError("Router IP must be an IPv4 address.")
    if ip.is_unspecified or ip.is_multicast or ip.is_loopback or str(ip) == "255.255.255.255":
        raise ValueError("Router IP must be a normal IPv4 address on your local network.")
    return str(ip)


def validate_dns(value, label):
    value = (value or "").strip()
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        raise ValueError("%s must be a valid IPv4 address, for example 1.1.1.1" % label)
    if ip.version != 4:
        raise ValueError("%s must be an IPv4 address (IPv6 is not supported here)." % label)
    if ip.is_unspecified or ip.is_multicast or ip.is_loopback or ip.is_link_local:
        raise ValueError("%s must be a normal DNS server address (not 0.0.0.0, 127.x, multicast or link-local)." % label)
    if str(ip) == "255.255.255.255":
        raise ValueError("%s cannot be the broadcast address." % label)
    return str(ip)


def ask_router_ip():
    """Ask whether the router is at the default IP; otherwise read a custom IP."""
    while True:
        try:
            answer = input(
                "Is your router at the default IP %s? [Y/n]: " % DEFAULT_ROUTER
            ).strip().lower()
        except EOFError:
            print()
            return DEFAULT_ROUTER

        if answer in ("", "y", "yes"):
            return DEFAULT_ROUTER

        if answer in ("n", "no"):
            while True:
                try:
                    value = input(
                        "Enter the router IP address (example %s): " % DEFAULT_ROUTER
                    ).strip()
                except EOFError:
                    print("\nNo IP address entered.")
                    raise SystemExit(1)
                try:
                    return validate_router_ip(value)
                except ValueError as exc:
                    print("  Error:", exc)

        # Convenience: allow the user to type the IP directly at the first question.
        try:
            return validate_router_ip(answer)
        except ValueError:
            print("  Please answer y (yes) or n (no), or type the router IP address.")


def prompt_dns():
    while True:
        primary = input("New primary DNS   (example 1.1.1.1): ").strip()
        try:
            primary = validate_dns(primary, "Primary DNS")
            break
        except ValueError as exc:
            print("  Error:", exc)
    while True:
        secondary = input("New secondary DNS (example 1.0.0.1): ").strip()
        try:
            secondary = validate_dns(secondary, "Secondary DNS")
            break
        except ValueError as exc:
            print("  Error:", exc)
    return primary, secondary


def backup_filename():
    return "huawei_lan_server_backup_%s.json" % datetime.now().strftime("%Y%m%d-%H%M%S")


def print_current(cfg):
    print("Current DHCP settings on the router:")
    print("  Primary DNS   (DNSServerone): %s" % cfg.get("DNSServerone", "(not set)"))
    print("  Secondary DNS (DNSServertwo): %s" % cfg.get("DNSServertwo", "(not set)"))
    print("  DHCP pool: %s - %s" % (cfg.get("MinIP", "?"), cfg.get("MaxIP", "?")))
    print("  DHCP lease time: %s seconds" % cfg.get("DHCPLeaseTime", "?"))
    print("  DHCP server enabled: %s" % cfg.get("ServerEnable", "?"))


def main():
    parser = argparse.ArgumentParser(
        description="Change the DNS servers handed out by the router's DHCP server "
                    "(Huawei WiFi AX3). Run without arguments for interactive mode."
    )
    parser.add_argument("--router", default=None,
                        help="Router IP address (default: %s). If omitted, the script "
                             "asks whether to use the default." % DEFAULT_ROUTER)
    parser.add_argument("--username", default=DEFAULT_USERNAME,
                        help="Router admin username (default: %s)" % DEFAULT_USERNAME)
    parser.add_argument("--password",
                        help="Router admin password. If omitted, you will be prompted (recommended).")
    parser.add_argument("--https", action="store_true",
                        help="Use HTTPS (self-signed certificate accepted). Default is HTTP.")
    parser.add_argument("--show", action="store_true",
                        help="Show the current DHCP DNS servers and exit.")
    parser.add_argument("--set", nargs=2, metavar=("PRIMARY", "SECONDARY"),
                        help="Set new primary and secondary DNS servers.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would be changed without saving anything.")
    parser.add_argument("--yes", "-y", action="store_true",
                        help="Do not ask for confirmation before saving.")
    parser.add_argument("--backup", metavar="FILE",
                        help="Where to save the backup of the current settings.")
    parser.add_argument("--debug", action="store_true",
                        help="Print extra debugging information.")
    args = parser.parse_args()

    if args.router is not None:
        try:
            router_ip = validate_router_ip(args.router)
        except ValueError as exc:
            print("ERROR:", exc)
            return 1
    else:
        router_ip = ask_router_ip()
    print("Using router at %s" % router_ip)

    password = args.password or os.environ.get("HUAWEI_ROUTER_PASSWORD")
    if not password:
        try:
            password = getpass.getpass("Router admin password (typing is hidden): ")
        except (EOFError, KeyboardInterrupt):
            print("\nCancelled.")
            return 1

    router = HuaweiRouter(router_ip, use_https=args.https, debug=args.debug)

    try:
        router.login(args.username, password)
        cfg = router.get_lan_server()
    except RouterError as exc:
        print("\nERROR:", exc)
        return 1

    print()
    print_current(cfg)
    print()

    if args.show:
        return 0

    if args.set:
        try:
            new_primary = validate_dns(args.set[0], "Primary DNS")
            new_secondary = validate_dns(args.set[1], "Secondary DNS")
        except ValueError as exc:
            print("ERROR:", exc)
            return 1
    else:
        try:
            answer = input("Do you want to change these DNS servers? [y/N]: ").strip().lower()
        except EOFError:
            answer = ""
        if answer not in ("y", "yes"):
            print("Nothing was changed.")
            return 0
        new_primary, new_secondary = prompt_dns()

    old_primary = cfg.get("DNSServerone", "")
    old_secondary = cfg.get("DNSServertwo", "")

    print()
    print("Requested change:")
    print("  Primary DNS:   %s  ->  %s" % (old_primary, new_primary))
    print("  Secondary DNS: %s  ->  %s" % (old_secondary, new_secondary))
    print()

    if old_primary == new_primary and old_secondary == new_secondary:
        print("The router already uses these DNS servers. Nothing to do.")
        return 0

    if args.dry_run:
        print("DRY RUN: nothing was sent to the router. No settings were changed.")
        return 0

    if not args.yes:
        try:
            confirm = input("Type YES to apply this change: ").strip()
        except EOFError:
            confirm = ""
        if confirm != "YES":
            print("Cancelled. Nothing was changed.")
            return 0

    backup_path = args.backup or backup_filename()
    try:
        with open(backup_path, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=2, ensure_ascii=False)
    except OSError as exc:
        print("ERROR: could not write backup file %s: %s" % (backup_path, exc))
        print("No change was made.")
        return 1
    print("Backup of the previous settings saved to: %s" % os.path.abspath(backup_path))

    new_cfg = dict(cfg)
    new_cfg["DNSServerone"] = new_primary
    new_cfg["DNSServertwo"] = new_secondary
    # dnsmode must remain "false" so the router distributes the custom DNS servers.
    new_cfg["dnsmode"] = "false"

    try:
        router.set_lan_server(new_cfg)
        confirmed = router.get_lan_server()
    except RouterError as exc:
        print("\nERROR while saving:", exc)
        print("Your old settings remain in use, or restore the backup if needed.")
        return 1

    print()
    if confirmed.get("DNSServerone") == new_primary and confirmed.get("DNSServertwo") == new_secondary:
        print("SUCCESS! The DHCP DNS servers were updated on the router.")
    else:
        print("WARNING: the router answered, but read-back values do not match what was requested.")
    print()
    print_current(confirmed)
    print()
    print("What to do now:")
    print("  - Devices already connected keep their old DNS until they renew the DHCP lease.")
    print("  - Easiest: turn Wi-Fi off and on again on the device, or unplug/replug the network cable.")
    print("  - To revert: run the script again with the old DNS values shown above,")
    print("    or keep the backup file: %s" % os.path.abspath(backup_path))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(130)
