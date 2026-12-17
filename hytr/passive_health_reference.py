"""Correlate Telegram observations without attributing failures to filtering.

Pure decision logic; this module neither generates traffic nor changes routes.
A valid HTTPS Bot API error proves an API response, not successful delivery.
"""
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Observation:
    at: int
    outcome: str  # ok, api_error, no_response, unknown
    origin: str   # gateway, server
    method: str   # sendMessage, getMe

    def __post_init__(self):
        if type(self.at) is not int or self.at <= 0:
            raise ValueError("invalid observation time")
        if self.outcome not in ("ok", "api_error", "no_response", "unknown"):
            raise ValueError("invalid outcome")
        if self.origin not in ("gateway", "server"):
            raise ValueError("invalid origin")
        if self.method not in ("sendMessage", "getMe"):
            raise ValueError("invalid method")


def correlate(gateway: Optional[Observation], server: Optional[Observation],
              now: int, max_age: int = 180, max_skew: int = 60,
              comparable_egress: bool = False) -> str:
    """Compare recent evidence; no result proves client ingress or TSPU."""
    if type(now) is not int or type(max_age) is not int or type(max_skew) is not int:
        raise ValueError("invalid timing parameters")
    if now <= 0 or max_age <= 0 or max_skew < 0:
        raise ValueError("invalid timing parameters")
    if gateway is not None and gateway.origin != "gateway":
        raise ValueError("wrong gateway origin")
    if server is not None and server.origin != "server":
        raise ValueError("wrong server origin")
    def fresh(obs):
        return obs is not None and 0 <= now - obs.at <= max_age
    g = gateway if fresh(gateway) else None
    s = server if fresh(server) else None
    responded = ("ok", "api_error")
    if g is not None and g.outcome in responded:
        return "CASCADE_API_REACHABLE"
    if g is None or g.outcome != "no_response":
        return "SERVER_API_REACHABLE" if s is not None and s.outcome in responded else "UNKNOWN"
    if s is None or abs(g.at - s.at) > max_skew or not comparable_egress:
        return "CASCADE_API_NO_RESPONSE"
    if s.outcome in responded:
        return "CASCADE_PATH_SUSPECTED"
    if s.outcome == "no_response":
        return "SHARED_API_OR_NETWORK_FAILURE_POSSIBLE"
    return "CASCADE_API_NO_RESPONSE"
