"""Check a deployment's email configuration before live delivery (D4e-1, D4e-10).

    python -m app.scripts.check_email_config
    python -m app.scripts.check_email_config --dns --dkim-selector <selector> \\
        --return-path <bounce host, e.g. pm-bounces.mail.example.org>

Settings checks run offline. ``--dns`` also looks up SPF, DKIM, DMARC and the Return-Path CNAME
for the From domain. Prints PASS/WARN/FAIL lines and exits 1 on any FAIL. Never prints secret
values: only whether they're set, their key versions and counts. Sends nothing, logs in to
nothing.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from app.core import envelope, suppression_keys
from app.core.config import Settings, get_settings, parse_webhook_credentials

Level = Literal["PASS", "WARN", "FAIL"]
POSTMARK_RETURN_PATH_TARGET = "pm.mtasv.net"  # confirm at setup


@dataclass(frozen=True)
class Check:
    level: Level
    name: str
    detail: str


def from_domain(settings: Settings) -> str:
    return settings.email_from.rsplit("@", 1)[-1].strip(">").strip().lower()


def config_checks(settings: Settings) -> list[Check]:
    checks: list[Check] = []

    def add(ok: bool, name: str, detail: str, *, warn: bool = False) -> None:
        checks.append(Check("PASS" if ok else ("WARN" if warn else "FAIL"), name, detail))

    add(settings.is_deployed, "environment", f"{settings.environment.value}", warn=True)
    add(settings.email_backend == "smtp", "backend", f"EMAIL_BACKEND={settings.email_backend}")
    add(
        settings.email_provider == "postmark",
        "provider",
        f"EMAIL_PROVIDER={settings.email_provider} (postmark adds tracking-off headers)",
    )
    if settings.email_provider == "postmark":
        # Confirmed in Postmark's SMTP guide (2026-12): smtp.postmarkapp.com, ports 25/2525/587,
        # STARTTLS; server token as both username and password, stream in X-PM-Message-Stream.
        add(
            settings.smtp_host == "smtp.postmarkapp.com",
            "postmark smtp host",
            settings.smtp_host,
            warn=True,
        )
        add(settings.smtp_port in (25, 2525, 587), "postmark smtp port", str(settings.smtp_port))
        add(
            settings.email_provider_server_id is not None,
            "provider server id",
            "set (other environments' events are ignored)"
            if settings.email_provider_server_id is not None
            else "EMAIL_PROVIDER_SERVER_ID missing: other environments' events would apply",
        )
    add(
        settings.smtp_starttls or settings.smtp_ssl,
        "transport security",
        "STARTTLS" if settings.smtp_starttls else ("implicit TLS" if settings.smtp_ssl else "none"),
    )
    add(
        bool(settings.smtp_username and settings.smtp_password),
        "smtp credentials",
        "set" if settings.smtp_username and settings.smtp_password else "missing",
    )
    domain = from_domain(settings)
    local = settings.email_from.rsplit("@", 1)[0].split("<")[-1].strip().lower()
    add(
        domain.count(".") >= 2,
        "sending subdomain",
        f"From domain {domain} (expected a dedicated subdomain such as mail.<domain>)",
    )
    add(
        local.replace("-", "") in ("noreply", "donotreply"),
        "no-reply sender",
        f"From local part {local!r}",
        warn=True,
    )
    add(
        not domain.endswith((".local", ".example", ".test", ".invalid", "localhost")),
        "real From domain",
        domain,
    )
    add(
        not settings.retain_sent_email_bodies,
        "bodies not retained",
        "sent mail is scrubbed",
    )
    add(bool(settings.email_message_stream), "message stream", settings.email_message_stream)
    try:
        keys = envelope.parse_keys(settings.email_encryption_keys)
        add(bool(keys), "encryption keys", "versions " + ",".join(v for v, _ in keys) or "none")
    except ValueError as exc:
        add(False, "encryption keys", f"malformed: {exc}")
    try:
        hashing = suppression_keys.parse_keys(settings.email_suppression_keys)
        add(
            bool(hashing),
            "suppression hashing keys",
            "versions " + ",".join(v for v, _ in hashing) or "none",
        )
    except ValueError as exc:
        add(False, "suppression hashing keys", f"malformed: {exc}")
    try:
        pairs = parse_webhook_credentials(settings.email_webhook_credentials)
        add(bool(pairs), "webhook credentials", f"{len(pairs)} pair(s)")
        if pairs and (settings.smtp_password or "") in {p for _, p in pairs}:
            add(False, "webhook credentials", "must differ from the SMTP password")
    except ValueError as exc:
        add(False, "webhook credentials", f"malformed: {exc}")
    networks = settings.email_webhook_allowed_networks
    add(
        bool(networks),
        "webhook IP allowlist",
        f"{len(networks.split(','))} network(s)" if networks else "not set (optional)",
        warn=True,
    )
    add(
        settings.frontend_url.startswith("https://"),
        "links use https",
        settings.frontend_url,
    )
    return checks


Resolver = Callable[[str, str], list[str]]


def _dns_resolver(name: str, record: str) -> list[str]:
    import dns.exception
    import dns.resolver

    try:
        answer = dns.resolver.resolve(name, record, lifetime=5)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except dns.exception.DNSException as exc:
        raise LookupError(type(exc).__name__) from None
    if record == "TXT":
        return [b"".join(r.strings).decode("utf-8", "replace") for r in answer]  # type: ignore[attr-defined]
    return [r.to_text().rstrip(".").lower() for r in answer]


def _tags(record: str) -> dict[str, str]:
    pairs = (part.strip().split("=", 1) for part in record.split(";") if "=" in part)
    return {key.strip().lower(): value.strip() for key, value in pairs}


def dns_checks(
    domain: str,
    *,
    dkim_selector: str | None,
    return_path: str | None,
    resolve: Resolver = _dns_resolver,
) -> list[Check]:
    checks: list[Check] = []

    def lookup(name: str, record: str) -> list[str] | None:
        try:
            return resolve(name, record)
        except LookupError as exc:
            checks.append(Check("FAIL", f"dns {record} {name}", f"lookup failed: {exc}"))
            return None

    txt = lookup(domain, "TXT")
    if txt is not None:
        spf = [r for r in txt if r.lower().startswith("v=spf1")]
        if len(spf) == 1:
            checks.append(Check("PASS", "SPF", spf[0][:120]))
        else:
            checks.append(
                Check("FAIL" if len(spf) > 1 else "WARN", "SPF", f"{len(spf)} SPF record(s)")
            )
    if dkim_selector:
        dkim = lookup(f"{dkim_selector}._domainkey.{domain}", "TXT")
        if dkim is not None:
            ok = any(bool(_tags(r).get("p")) for r in dkim)  # empty p= means revoked
            checks.append(Check("PASS" if ok else "FAIL", "DKIM", f"selector {dkim_selector}"))
    else:
        checks.append(Check("FAIL", "DKIM", "pass --dkim-selector (from the provider)"))
    labels = domain.split(".")
    dmarc_hosts = [f"_dmarc.{'.'.join(labels[i:])}" for i in range(len(labels) - 1)]
    policy = None
    for host in dmarc_hosts:  # the subdomain's own record, else the organizational domain's
        found = lookup(host, "TXT")
        records = [r for r in (found or []) if r.upper().startswith("V=DMARC1")]
        if records:
            policy = records[0]
            break
    if policy is None:
        checks.append(Check("FAIL", "DMARC", "no v=DMARC1 record"))
    else:
        tags = dict(part.strip().split("=", 1) for part in policy.split(";") if "=" in part.strip())
        p = (tags.get("sp") or tags.get("p") or "").lower()
        level: Level = "PASS" if p in ("quarantine", "reject") else "WARN"
        checks.append(Check(level, "DMARC", f"policy {p or 'missing'}"))
    if return_path:
        target = lookup(return_path, "CNAME")
        if target is not None:
            ok = POSTMARK_RETURN_PATH_TARGET in target
            checks.append(
                Check(
                    "PASS" if ok else "FAIL",
                    "Return-Path",
                    f"{return_path} -> {', '.join(target) or 'nothing'}",
                )
            )
        if not return_path.endswith("." + domain) and return_path != domain:
            checks.append(Check("FAIL", "Return-Path", "must be under the From domain"))
    else:
        checks.append(Check("FAIL", "Return-Path", "pass --return-path (custom bounce domain)"))
    return checks


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dns", action="store_true", help="also check SPF/DKIM/DMARC/Return-Path")
    parser.add_argument("--dkim-selector")
    parser.add_argument("--return-path")
    args = parser.parse_args()
    settings = get_settings()
    checks = config_checks(settings)
    if args.dns:
        checks += dns_checks(
            from_domain(settings), dkim_selector=args.dkim_selector, return_path=args.return_path
        )
    for check in checks:
        print(f"{check.level:4}  {check.name}: {check.detail}")
    failed = sum(c.level == "FAIL" for c in checks)
    print(f"\n{failed} failure(s). Live delivery requires 0." if failed else "\nReady.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
