from enum import Enum


class NagerDateHealthStatus(str, Enum):
    OK = "ok"
    EXTERNAL_SERVER_ERROR = "external_server_error"
    UNAVAILABLE = "unavailable"
