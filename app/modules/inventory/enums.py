from enum import Enum, StrEnum


class DeviceType(StrEnum):
    TERMINAL = "terminal"
    ROUTER = "router"


class DeviceStatus(str, Enum):
    ACTIVE = "active"
    STORAGE = "storage"
    ISSUED = "issued"
    INSTALLED = "installed"
    REPAIR = "repair"
    RETIRED = "retired"


class DeviceSortBy(str, Enum):
    MANUFACTURER = "manufacturer"


class SortOrder(str, Enum):
    ASC = "asc"
    DESC = "desc"


class BalanceTransactionType(str, Enum):
    DEPOSIT = "deposit"
    SUPPLY_PAYMENT = "supply_payment"
