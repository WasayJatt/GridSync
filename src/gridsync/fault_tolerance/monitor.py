from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from threading import RLock
from time import monotonic, time


class PeerState(StrEnum):
    UNKNOWN = "UNKNOWN"
    HEALTHY = "HEALTHY"
    SUSPECTED_UNAVAILABLE = "SUSPECTED_UNAVAILABLE"


@dataclass(frozen=True, slots=True)
class PeerHealth:
    peer_id: str
    state: PeerState
    last_seen_unix: float | None
    missed_for_seconds: float | None


class PeerMonitor:
    """Heartbeat timeout monitor; timeout means suspected unavailability, not proof of failure."""

    def __init__(self, timeout_seconds: float = 5.0, store=None) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.timeout_seconds = timeout_seconds
        self._store = store
        self._lock = RLock()
        self._peers: dict[str, dict] = {}

    def register_peer(self, peer_id: str) -> PeerHealth:
        if not peer_id:
            raise ValueError("peer_id is required")
        with self._lock:
            current = self._peers.get(peer_id)
            if current is None:
                current = {
                    "last_seen_monotonic": None,
                    "last_seen_unix": None,
                    "state": PeerState.UNKNOWN,
                }
                self._peers[peer_id] = current
            result = self._snapshot(peer_id, current, monotonic())
        self._persist(result)
        return result

    def heartbeat(self, peer_id: str, received_at_monotonic: float | None = None) -> PeerHealth:
        if not peer_id:
            raise ValueError("peer_id is required")
        now_mono = received_at_monotonic if received_at_monotonic is not None else monotonic()
        now_unix = time()
        with self._lock:
            current = self._peers.setdefault(peer_id, {})
            current.update({
                "last_seen_monotonic": now_mono,
                "last_seen_unix": now_unix,
                "state": PeerState.HEALTHY,
            })
            result = self._snapshot(peer_id, current, now_mono)
        self._persist(result)
        return result

    def check_timeouts(self, now_monotonic: float | None = None) -> list[PeerHealth]:
        now = now_monotonic if now_monotonic is not None else monotonic()
        changed = []
        with self._lock:
            for peer_id, current in self._peers.items():
                last_seen = current.get("last_seen_monotonic")
                if last_seen is not None and now - last_seen > self.timeout_seconds:
                    if current["state"] != PeerState.SUSPECTED_UNAVAILABLE:
                        current["state"] = PeerState.SUSPECTED_UNAVAILABLE
                        changed.append(self._snapshot(peer_id, current, now))
        for item in changed:
            self._persist(item)
        return changed

    def get_status(self, peer_id: str) -> PeerHealth:
        with self._lock:
            if peer_id not in self._peers:
                raise KeyError(f"Peer is not registered: {peer_id}")
            return self._snapshot(peer_id, self._peers[peer_id], monotonic())

    def list_status(self) -> list[PeerHealth]:
        with self._lock:
            now = monotonic()
            return [self._snapshot(peer_id, data, now) for peer_id, data in sorted(self._peers.items())]

    def _snapshot(self, peer_id: str, data: dict, now: float) -> PeerHealth:
        last = data.get("last_seen_monotonic")
        return PeerHealth(
            peer_id=peer_id,
            state=data.get("state", PeerState.UNKNOWN),
            last_seen_unix=data.get("last_seen_unix"),
            missed_for_seconds=max(0.0, now - last) if last is not None else None,
        )

    def _persist(self, health: PeerHealth) -> None:
        if self._store is None:
            return
        self._store.save_peer_status(
            health.peer_id,
            health.state.value,
            health.last_seen_unix,
            {"missed_for_seconds": health.missed_for_seconds},
        )
        self._store.append_event(
            "peer_status_changed",
            health.peer_id,
            {
                "status": health.state.value,
                "missed_for_seconds": health.missed_for_seconds,
            },
        )


@dataclass(frozen=True, slots=True)
class ReconciliationResult:
    decision: str
    selected_record: dict | None
    reason: str


def reconcile_transaction_records(
    local_record: Mapping | None, remote_record: Mapping | None
) -> ReconciliationResult:
    """Choose a newer version; never silently resolve equal-version conflicts."""
    if local_record is None and remote_record is None:
        return ReconciliationResult("NONE", None, "No record exists on either peer")
    if local_record is None:
        return ReconciliationResult("REMOTE", dict(remote_record), "Only the remote record exists")
    if remote_record is None:
        return ReconciliationResult("LOCAL", dict(local_record), "Only the local record exists")

    local_version = int(local_record.get("version", 0))
    remote_version = int(remote_record.get("version", 0))
    if local_version > remote_version:
        return ReconciliationResult("LOCAL", dict(local_record), "Local record has the newer version")
    if remote_version > local_version:
        return ReconciliationResult("REMOTE", dict(remote_record), "Remote record has the newer version")

    local_state = local_record.get("state")
    remote_state = remote_record.get("state")
    local_payload = local_record.get("payload")
    remote_payload = remote_record.get("payload")
    if local_state == remote_state and local_payload == remote_payload:
        return ReconciliationResult("IDENTICAL", dict(local_record), "Records match at the same version")
    return ReconciliationResult(
        "CONFLICT",
        None,
        "Equal-version records differ; manual or application-level resolution is required",
    )



def reconcile_and_store_transaction(store, transaction_id: str, remote_record: Mapping):
    """Reconcile a remote snapshot with local persistence and surface conflicts."""
    if not transaction_id:
        raise ValueError("transaction_id is required")
    if remote_record.get("transaction_id") != transaction_id:
        raise ValueError("Remote snapshot transaction_id does not match the requested transaction")

    local_record = store.get_transaction(transaction_id)
    result = reconcile_transaction_records(local_record, remote_record)

    if result.decision == "REMOTE" and result.selected_record is not None:
        selected = result.selected_record
        payload = selected.get("payload")
        if not isinstance(payload, Mapping):
            raise ValueError("Remote transaction payload must be an object")
        store.save_transaction(
            transaction_id,
            str(selected["state"]),
            payload,
            version=int(selected["version"]),
        )
        store.append_event(
            "transaction_recovered_from_peer",
            transaction_id,
            {"version": int(selected["version"])},
        )
    elif result.decision == "CONFLICT":
        store.append_event(
            "transaction_reconciliation_conflict",
            transaction_id,
            {"reason": result.reason},
        )
    return result
