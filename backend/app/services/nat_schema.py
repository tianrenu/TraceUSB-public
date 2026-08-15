from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class NatSourceSchema:
    source_type: str
    required_for_import: tuple[str, ...]
    consumed_by_nat_trace: tuple[str, ...]
    optional: tuple[str, ...]
    normalized_csv_fields: tuple[str, ...]

    @property
    def accepted_fields(self) -> frozenset[str]:
        return frozenset(self.normalized_csv_fields)


NAT_SOURCE_SCHEMAS: dict[str, NatSourceSchema] = {
    "firewall_log": NatSourceSchema(
        source_type="firewall_log",
        required_for_import=(
            "event_time",
            "src_ip",
            "src_port",
            "dst_ip",
            "dst_port",
            "protocol",
        ),
        consumed_by_nat_trace=(
            "event_time",
            "timezone",
            "src_ip",
            "src_port",
            "dst_ip",
            "dst_port",
            "nat_src_ip",
            "protocol",
        ),
        optional=("timezone", "nat_src_ip"),
        normalized_csv_fields=(
            "event_time",
            "timezone",
            "src_ip",
            "src_port",
            "dst_ip",
            "dst_port",
            "nat_src_ip",
            "protocol",
        ),
    ),
    "router_nat": NatSourceSchema(
        source_type="router_nat",
        required_for_import=(
            "event_time",
            "inside_local_ip",
            "inside_local_port",
            "inside_global_ip",
            "inside_global_port",
            "outside_global_ip",
            "outside_global_port",
            "protocol",
        ),
        consumed_by_nat_trace=(
            "event_time",
            "timezone",
            "inside_local_ip",
            "inside_global_ip",
            "inside_global_port",
            "outside_global_ip",
            "outside_global_port",
            "protocol",
        ),
        optional=("timezone",),
        normalized_csv_fields=(
            "event_time",
            "timezone",
            "inside_local_ip",
            "inside_local_port",
            "inside_global_ip",
            "inside_global_port",
            "outside_global_ip",
            "outside_global_port",
            "protocol",
        ),
    ),
    "dhcp_inventory": NatSourceSchema(
        source_type="dhcp_inventory",
        required_for_import=("ip",),
        consumed_by_nat_trace=(
            "ip",
            "hostname",
            "mac",
            "user",
            "department",
            "asset_owner",
        ),
        optional=("hostname", "mac", "user", "department", "asset_owner"),
        normalized_csv_fields=(
            "ip",
            "hostname",
            "mac",
            "user",
            "department",
            "asset_owner",
        ),
    ),
}

NAT_CONSUMED_SOURCE_TYPES = frozenset(NAT_SOURCE_SCHEMAS)

REQUIRED_COLUMNS_BY_SOURCE_TYPE: dict[str, set[str]] = {
    source_type: set(schema.required_for_import)
    for source_type, schema in NAT_SOURCE_SCHEMAS.items()
}


def get_nat_schema(target_source_type: str) -> NatSourceSchema:
    normalized = target_source_type.strip().lower()
    try:
        return NAT_SOURCE_SCHEMAS[normalized]
    except KeyError as exc:
        allowed = ", ".join(NAT_SOURCE_SCHEMAS)
        raise ValueError(
            f"target_source_type must be one of: {allowed}"
        ) from exc
