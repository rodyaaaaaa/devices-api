from app.modules.inventory.enums import DeviceStatus


class DeviceLifecycleError(ValueError):
    pass


_TRANSITIONS: dict[str, dict[DeviceStatus, frozenset[DeviceStatus]]] = {
    "patch": {
        DeviceStatus.ACTIVE: frozenset({DeviceStatus.STORAGE, DeviceStatus.REPAIR}),
        DeviceStatus.STORAGE: frozenset({DeviceStatus.ACTIVE, DeviceStatus.REPAIR}),
        DeviceStatus.REPAIR: frozenset({DeviceStatus.ACTIVE, DeviceStatus.STORAGE}),
    },
    "issue": {
        DeviceStatus.ACTIVE: frozenset({DeviceStatus.ISSUED}),
        DeviceStatus.STORAGE: frozenset({DeviceStatus.ISSUED}),
    },
    "install": {
        DeviceStatus.ACTIVE: frozenset({DeviceStatus.INSTALLED}),
        DeviceStatus.STORAGE: frozenset({DeviceStatus.INSTALLED}),
    },
    "return": {
        DeviceStatus.ISSUED: frozenset({DeviceStatus.ACTIVE, DeviceStatus.STORAGE}),
    },
    "reopen_issue": {
        DeviceStatus.ACTIVE: frozenset({DeviceStatus.ISSUED}),
        DeviceStatus.STORAGE: frozenset({DeviceStatus.ISSUED}),
    },
    "retire": {
        DeviceStatus.ACTIVE: frozenset({DeviceStatus.RETIRED}),
        DeviceStatus.STORAGE: frozenset({DeviceStatus.RETIRED}),
        DeviceStatus.REPAIR: frozenset({DeviceStatus.RETIRED}),
        DeviceStatus.INSTALLED: frozenset({DeviceStatus.RETIRED}),
    },
}

_CREATABLE_STATUSES = frozenset(
    {
        DeviceStatus.ACTIVE,
        DeviceStatus.STORAGE,
        DeviceStatus.REPAIR,
    }
)
_PATCHABLE_STATUSES = frozenset(
    {DeviceStatus.ACTIVE, DeviceStatus.STORAGE, DeviceStatus.REPAIR}
)


def validate_initial_status(status: DeviceStatus) -> None:
    if status not in _CREATABLE_STATUSES:
        raise DeviceLifecycleError(
            "Use the issue or installation workflow for this status"
        )


def validate_patch_target(status: DeviceStatus) -> None:
    if status not in _PATCHABLE_STATUSES:
        raise DeviceLifecycleError(
            "Use a dedicated workflow to change this status"
        )


def validate_transition(
    current: DeviceStatus | str,
    target: DeviceStatus | str,
    operation: str,
) -> None:
    current_status = DeviceStatus(current)
    target_status = DeviceStatus(target)
    if current_status == target_status and operation == "patch":
        return
    allowed = _TRANSITIONS.get(operation, {}).get(current_status, frozenset())
    if target_status not in allowed:
        raise DeviceLifecycleError(
            f"Cannot change device status from '{current_status.value}' "
            f"to '{target_status.value}' through '{operation}'"
        )


def validate_available_for_workflow(status: DeviceStatus | str, issued_to: str | None) -> None:
    if issued_to is not None or DeviceStatus(status) not in {
        DeviceStatus.ACTIVE,
        DeviceStatus.STORAGE,
    }:
        raise DeviceLifecycleError("Device is not available in stock")
