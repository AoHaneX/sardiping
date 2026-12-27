"""One-shot connection diagnostic: a short checklist, then a **probable** explanation.

The verdict is a reading of the evidence, never a certainty: from one place a PC cannot tell a provider outage from a
faulty box. The wording says "probable"; the checks are listed so the user (or an assistant) can see why.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any

from ..core.latency import LatencyWindow
from ..i18n import tr
from ..models.settings import Settings
from .probes import Probes

PINGS = 8


@dataclass
class Check:
    id: str  # interface | gateway | internet | dns | https | latency
    label: str
    status: str  # ok | warn | fail | skipped
    detail: str = ""
    value: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "label": self.label, "status": self.status, "detail": self.detail, "value": self.value}


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)
    verdict: str = ""
    cause: str = "none"  # none | interface | local | provider | dns | https | degraded | cancelled
    adapter: dict[str, Any] = field(default_factory=dict)  # name and link speed only: no address leaves the machine

    def get(self, check_id: str) -> Check:
        return next(c for c in self.checks if c.id == check_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "cause": self.cause,
            "adapter": self.adapter,
            "checks": [c.to_dict() for c in self.checks],
        }


def _host_port(target: str) -> tuple[str, int]:
    host, _, port = target.rpartition(":")
    return host, int(port)


def run_diagnostic(
    probes: Probes,
    settings: Settings,
    interface: str | None,
    cancel: threading.Event,
    progress: Any = None,
) -> Report:
    """Runs the checks one after the other (a diagnostic is not a hot path) and stops early when cancelled."""
    report, timeout = Report(), settings.probe_timeout_ms
    steps = 6

    def done(i: int) -> None:
        if progress:
            progress("diagnostic", i / steps, None, 0)

    # 1. interface ------------------------------------------------------------------------------------------------
    adapters = [a for a in probes.net.adapters() if a.usable]
    adapter = next((a for a in adapters if a.name == interface), adapters[0] if adapters else None)
    if adapter is None:
        report.checks.append(
            Check("interface", tr("Interface réseau"), "fail", tr("Aucune interface active avec une adresse."))
        )
    else:
        report.adapter = {"name": adapter.name, "speed_mbps": adapter.speed_mbps, "wifi": adapter.is_wifi}
        detail = adapter.name + (f" · {adapter.speed_mbps} Mb/s" if adapter.speed_mbps else "")
        report.checks.append(Check("interface", tr("Interface réseau"), "ok", detail))
    done(1)

    # 2. gateway --------------------------------------------------------------------------------------------------
    gateway = probes.net.default_gateway() if adapter else None
    if gateway is None:
        report.checks.append(Check("gateway", tr("Routeur (passerelle)"), "skipped" if adapter is None else "fail",
                                   tr("Aucune passerelle par défaut trouvée.")))  # fmt: skip
    else:
        reply = probes.icmp.ping(gateway.address, timeout)
        if not reply.ok:  # many routers ignore ICMP: ask a service they always run before declaring it dead
            reply = next(
                (r for r in (probes.tcp.connect(gateway.address, p, timeout) for p in (443, 80, 53)) if r.ok), reply
            )
        status = "ok" if reply.ok else "fail"
        report.checks.append(
            Check(
                "gateway",
                tr("Routeur (passerelle)"),
                status,
                tr("Répond") if reply.ok else tr("Ne répond pas."),
                reply.rtt_ms,
            )
        )
    done(2)
    if cancel.is_set():
        report.cause, report.verdict = "cancelled", tr("Diagnostic annulé.")
        return report

    # 3. Internet by address (no DNS involved) --------------------------------------------------------------------
    answered, asked, via = 0, 0, ""
    for host in settings.icmp_targets[:3]:
        asked += 1
        if probes.icmp.ping(host, timeout).ok:
            answered, via = answered + 1, "ICMP"
    if not answered:  # ICMP can be filtered while the Internet works: try TCP before concluding
        for target in settings.tcp_targets[:3]:
            host, port = _host_port(target)
            if probes.tcp.connect(host, port, timeout).ok:
                answered, via = answered + 1, "TCP"
        asked = max(asked, len(settings.tcp_targets[:3]))
    detail = tr("{n} destination(s) sur {m} répondent").format(n=answered, m=asked)
    if via == "TCP":
        detail += " " + tr("(ICMP semble filtré, TCP répond)")
    report.checks.append(Check("internet", tr("Internet (par adresse)"), "ok" if answered else "fail", detail))
    done(3)

    # 4. DNS ------------------------------------------------------------------------------------------------------
    dns = probes.dns.resolve(settings.dns_name, timeout)
    report.checks.append(
        Check(
            "dns",
            tr("Résolution DNS"),
            "ok" if dns.ok else "fail",
            settings.dns_name if dns.ok else tr("La résolution échoue."),
            dns.rtt_ms,
        )
    )
    done(4)

    # 5. HTTPS ----------------------------------------------------------------------------------------------------
    https = probes.http.check(settings.https_url, timeout)
    report.checks.append(
        Check(
            "https",
            tr("Connexion HTTPS"),
            "ok" if https.ok else "fail",
            "" if https.ok else (https.error or tr("Échec.")),
            https.rtt_ms,
        )
    )
    done(5)

    # 6. latency, jitter and loss over a short burst ----------------------------------------------------------------
    window = LatencyWindow(PINGS)
    host = settings.icmp_targets[0] if settings.icmp_targets else ""
    for _ in range(PINGS if via == "ICMP" and host else 0):  # no burst when ICMP is filtered
        if cancel.is_set():
            break
        window.add(probes.icmp.ping(host, timeout).rtt_ms)
    if window.count < PINGS:
        report.checks.append(Check("latency", tr("Latence, gigue et perte"), "skipped", tr("Non mesurées.")))
    else:
        loss, jitter, avg = window.loss_pct() or 0.0, window.jitter(), window.average()
        bad = (avg is not None and avg > settings.latency_warn_ms) or loss >= settings.loss_warn_pct
        parts = [f"{avg:.0f} ms" if avg is not None else tr("aucune réponse"), tr("perte {p:.0f} %").format(p=loss)]
        if jitter is not None:
            parts.append(tr("gigue {j:.0f} ms").format(j=jitter))
        report.checks.append(
            Check("latency", tr("Latence, gigue et perte"), "warn" if bad else "ok", " · ".join(parts), avg)
        )
    done(6)

    report.cause, report.verdict = _conclude(report, bool(answered))
    return report


def _conclude(report: Report, internet: bool) -> tuple[str, str]:
    ok = {c.id: c.status for c in report.checks}
    if ok["interface"] == "fail":
        return "interface", tr(
            "Aucune interface réseau utilisable : câble débranché, Wi-Fi coupé ou carte désactivée, c'est probable."
        )
    if not internet and ok["gateway"] == "fail":
        return "local", tr("Le routeur ne répond pas : un problème local (Wi-Fi, câble, box éteinte) est probable.")
    if not internet:
        return "provider", tr(
            "Le routeur répond mais aucune destination Internet : la liaison vers Internet est probablement coupée. L'origine (box, fournisseur) ne peut pas être établie d'ici."
        )
    if ok["dns"] == "fail":
        return "dns", tr("Internet répond par adresse mais pas par nom : un problème de DNS est probable.")
    if ok["https"] == "fail":
        return "https", tr(
            "Les adresses et les noms répondent mais pas HTTPS : un filtre, un proxy ou le site de test est possible."
        )
    if ok["latency"] == "warn":
        return "degraded", tr("La connexion fonctionne mais elle est dégradée (latence ou pertes élevées).")
    return "none", tr("Aucun problème détecté à cet instant.")
