"""Connection state from several observations, with confirmation counts and hysteresis. No I/O, no Qt.

Principles (docs/mesures-reseau.md):

* one failed probe never raises an alert: an outage needs ``fail_streak`` failed probes **and** ``offline_confirmations``
  consecutive deep checks in which no independent external destination answered (ICMP *or* TCP);
* a blocked ICMP is not an outage: the deep check also tries TCP, and ``external_ok`` counts either;
* a name that does not resolve while IP addresses answer is a probable DNS fault, not an outage;
* every threshold has an exit margin (hysteresis) so that a value hovering around it does not flap;
* the verdicts are hypotheses: the reasons say what was observed and what it probably means, never "the provider is down".
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..i18n import tr
from ..models.records import OUTAGE_STATES, ConnState


@dataclass(frozen=True)
class Thresholds:
    latency_warn_ms: float = 150.0
    loss_warn_pct: float = 5.0
    jitter_warn_ms: float = 50.0
    fail_streak: int = 3
    offline_confirmations: int = 2
    dns_confirmations: int = 2
    recover_streak: int = 2
    interface_confirmations: int = 2
    min_loss_samples: int = 10
    min_lost: int = 3  # a single lost probe is never "significant loss", whatever the window size
    reconnected_hold_s: float = 10.0
    exit_margin: float = 0.8  # a flag clears below this share of its threshold (loss: half of it)


@dataclass(frozen=True)
class Evidence:
    paused: bool = False
    grace: bool = False  # just resumed from sleep: outages are not declared while the adapters come back
    interface_up: bool | None = None  # None: unknown
    iface_seq: int = (
        0  # increases with every reading of the adapters: one reading is one confirmation, however often asked
    )
    gateway_ok: bool | None = None
    external_ok: int | None = None  # destinations that answered in the last deep check; None: no deep check yet
    external_total: int = 0
    dns_ok: bool | None = None
    deep_seq: int = 0  # increases with every finished deep check, so one check is never counted twice
    probe_fail_streak: int = 0
    probe_ok_streak: int = 0
    probes_in_window: int = 0
    loss_pct: float | None = None
    latency_ms: float | None = None  # recent average of the answered probes
    jitter_ms: float | None = None
    icmp_blocked: bool = False
    loaded: bool = False  # an active test saturates the line: latency, loss and jitter flags keep their last value


@dataclass(frozen=True)
class Verdict:
    state: ConnState
    reasons: tuple[str, ...] = ()
    flags: frozenset[str] = field(default_factory=frozenset)


class ConnectionAnalyzer:
    def __init__(self, thresholds: Thresholds | None = None) -> None:
        self.th = thresholds or Thresholds()
        self.reset()

    def reset(self) -> None:
        """Forget everything (after a suspension or a pause): the next verdict starts from fresh evidence."""
        self._hard: ConnState | None = None
        self._flags: set[str] = set()
        self._deep_seq = -1
        self._offline_conf = 0
        self._dns_conf = 0
        self._iface_down = 0
        self._iface_seq = -1
        self._reconnected_until = 0.0

    @property
    def hard_state(self) -> ConnState | None:
        return self._hard

    # ------------------------------------------------------------------------------------------------------------
    def evaluate(self, now: float, ev: Evidence) -> Verdict:
        th = self.th
        if ev.paused:
            return Verdict(ConnState.PAUSED, (tr("Surveillance suspendue."),))
        new_deep = ev.deep_seq != self._deep_seq
        self._deep_seq = ev.deep_seq
        new_iface = ev.iface_seq != self._iface_seq
        self._iface_seq = ev.iface_seq
        if ev.interface_up is not False:
            self._iface_down = 0
        elif new_iface:
            self._iface_down += 1
        if new_deep and ev.external_ok is not None and ev.external_total > 0:
            all_failed = ev.external_ok == 0
            self._offline_conf = self._offline_conf + 1 if all_failed else 0
            self._dns_conf = self._dns_conf + 1 if (ev.dns_ok is False and not all_failed) else 0

        candidate: ConnState | None = None
        if self._iface_down >= th.interface_confirmations:
            candidate = ConnState.INTERFACE_DOWN
        elif ev.probe_fail_streak >= th.fail_streak and self._offline_conf >= th.offline_confirmations:
            candidate = ConnState.OFFLINE
        elif self._dns_conf >= th.dns_confirmations:
            candidate = ConnState.DNS_FAILURE

        if candidate in OUTAGE_STATES and ev.grace:
            return Verdict(ConnState.UNKNOWN, (tr("Reprise après veille : vérification de la connexion en cours."),))
        if candidate is not None:
            if self._hard != candidate:
                self._hard, self._flags = candidate, set()
            return Verdict(candidate, self._hard_reasons(candidate, ev))
        if self._hard is not None and not self._recovered(ev, new_deep):
            return Verdict(self._hard, self._hard_reasons(self._hard, ev))
        if self._hard is not None:
            if self._hard in OUTAGE_STATES:
                self._reconnected_until = now + th.reconnected_hold_s
            self._hard = None

        if ev.probes_in_window == 0 and ev.external_ok is None:
            return Verdict(ConnState.UNKNOWN, (tr("Aucune mesure disponible pour le moment."),))
        self._update_flags(ev)
        reasons = self._soft_reasons(ev)
        if now < self._reconnected_until:
            return Verdict(ConnState.RECONNECTED, (tr("La connexion est revenue."), *reasons), frozenset(self._flags))
        return Verdict(self._soft_state(), reasons, frozenset(self._flags))

    # ------------------------------------------------------------------------------------------------------------
    def _recovered(self, ev: Evidence, new_deep: bool) -> bool:
        if self._hard == ConnState.INTERFACE_DOWN:
            return ev.interface_up is not False
        if self._hard == ConnState.DNS_FAILURE:
            return ev.dns_ok is not False and self._dns_conf == 0
        # OFFLINE: answers are back, and stay back for a few probes
        return ev.probe_ok_streak >= self.th.recover_streak or (
            new_deep and (ev.external_ok or 0) > 0 and ev.probe_ok_streak >= 1
        )

    def _update_flags(self, ev: Evidence) -> None:
        if ev.loaded or ev.probe_fail_streak >= 2:
            return  # under a test, or probes failing right now (an outage being confirmed, not packet loss)
        th, flags = self.th, self._flags

        def hysteresis(name: str, value: float | None, high: float, low: float) -> None:
            if value is None:
                return
            if value >= high:
                flags.add(name)
            elif value < low:
                flags.discard(name)

        hysteresis("high_latency", ev.latency_ms, th.latency_warn_ms, th.latency_warn_ms * th.exit_margin)
        if ev.probes_in_window >= th.min_loss_samples and ev.loss_pct is not None:
            lost = round(ev.loss_pct * ev.probes_in_window / 100)
            hysteresis(
                "loss", ev.loss_pct if lost >= th.min_lost else 0.0, th.loss_warn_pct, th.loss_warn_pct / 2 + 1e-9
            )
        hysteresis("jitter", ev.jitter_ms, th.jitter_warn_ms, th.jitter_warn_ms * th.exit_margin)

    def _soft_state(self) -> ConnState:
        latency, loss, jitter = (f in self._flags for f in ("high_latency", "loss", "jitter"))
        if (latency and loss) or ((latency or loss) and jitter):
            return ConnState.DEGRADED
        if latency:
            return ConnState.HIGH_LATENCY
        if loss:
            return ConnState.PACKET_LOSS
        return ConnState.DEGRADED if jitter else ConnState.STABLE

    def _soft_reasons(self, ev: Evidence) -> tuple[str, ...]:
        out: list[str] = []
        if "high_latency" in self._flags:
            out.append(tr("Latence élevée : {v} ms en moyenne récente.").format(v=round(ev.latency_ms or 0)))
        if "loss" in self._flags:
            out.append(tr("Pertes de paquets : {v} % sur la fenêtre de mesure.").format(v=round(ev.loss_pct or 0, 1)))
        if "jitter" in self._flags:
            out.append(tr("Gigue élevée : {v} ms.").format(v=round(ev.jitter_ms or 0)))
        if ev.loaded:
            out.append(tr("Un test actif sature la ligne : latence et pertes ne sont pas évaluées pendant ce temps."))
        if ev.icmp_blocked:
            out.append(tr("Le ping ICMP reste sans réponse alors que TCP fonctionne : la latence est mesurée en TCP."))
        return tuple(out)

    @staticmethod
    def _hard_reasons(state: ConnState, ev: Evidence) -> tuple[str, ...]:
        if state == ConnState.INTERFACE_DOWN:
            return (
                tr("L'interface réseau n'est pas connectée (câble débranché, Wi-Fi coupé ou adaptateur désactivé)."),
            )
        if state == ConnState.DNS_FAILURE:
            return (
                tr("Les adresses IP répondent mais la résolution de noms échoue : panne DNS probable."),
                tr("Le serveur DNS configuré (box, fournisseur ou résolveur public) est probablement en cause."),
            )
        reasons = [
            tr("Aucune des {n} destinations externes testées ne répond (ICMP ni TCP).").format(n=ev.external_total)
        ]
        if ev.gateway_ok is True:
            reasons.append(
                tr("La passerelle locale répond : la coupure se situe probablement au-delà du réseau local.")
            )
        elif ev.gateway_ok is False:
            reasons.append(
                tr(
                    "La passerelle locale ne répond pas non plus : problème probable sur le réseau local (box, câble, Wi-Fi)."
                )
            )
        else:
            reasons.append(tr("La passerelle locale n'a pas pu être testée : l'origine reste indéterminée."))
        return tuple(reasons)
