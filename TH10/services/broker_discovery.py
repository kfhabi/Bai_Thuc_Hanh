"""Announce the local MQTT broker on the greenhouse Wi-Fi interface."""

from contextlib import contextmanager
from ipaddress import IPv4Address


@contextmanager
def announce_broker(address, port):
    from zeroconf import IPVersion, ServiceInfo, Zeroconf

    service_type = "_secure-mqtt._tcp.local."
    hostname = "th10-broker-23110186"
    info = ServiceInfo(
        service_type,
        f"{hostname}.{service_type}",
        server=f"{hostname}.local.",
        addresses=[IPv4Address(address).packed],
        port=port,
    )
    with Zeroconf(interfaces=[address], ip_version=IPVersion.V4Only) as network:
        network.register_service(info)
        try:
            yield
        finally:
            network.unregister_service(info)
