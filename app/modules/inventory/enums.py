from enum import StrEnum


class DeviceType(StrEnum):
    TERMINAL = "terminal"
    ROUTER = "router"


class DeviceStatus(StrEnum):
    ACTIVE = "active"
    STORAGE = "storage"
    ISSUED = "issued"
    INSTALLED = "installed"
    REPAIR = "repair"
    RETIRED = "retired"
