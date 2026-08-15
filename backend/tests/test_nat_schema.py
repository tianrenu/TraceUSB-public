from app.services import nat_schema
from app.services.log_import import REQUIRED_COLUMNS_BY_SOURCE_TYPE


def test_nat_schema_preserves_current_import_requirements():
    assert nat_schema.REQUIRED_COLUMNS_BY_SOURCE_TYPE == {
        "firewall_log": {
            "event_time",
            "src_ip",
            "src_port",
            "dst_ip",
            "dst_port",
            "protocol",
        },
        "router_nat": {
            "event_time",
            "inside_local_ip",
            "inside_local_port",
            "inside_global_ip",
            "inside_global_port",
            "outside_global_ip",
            "outside_global_port",
            "protocol",
        },
        "dhcp_inventory": {"ip"},
    }
    assert REQUIRED_COLUMNS_BY_SOURCE_TYPE == nat_schema.REQUIRED_COLUMNS_BY_SOURCE_TYPE


def test_nat_schema_separates_import_required_from_nat_trace_consumed_fields():
    firewall = nat_schema.NAT_SOURCE_SCHEMAS["firewall_log"]
    router = nat_schema.NAT_SOURCE_SCHEMAS["router_nat"]
    dhcp = nat_schema.NAT_SOURCE_SCHEMAS["dhcp_inventory"]

    assert firewall.consumed_by_nat_trace == (
        "event_time",
        "timezone",
        "src_ip",
        "src_port",
        "dst_ip",
        "dst_port",
        "nat_src_ip",
        "protocol",
    )
    assert "inside_local_port" in router.required_for_import
    assert "inside_local_port" not in router.consumed_by_nat_trace
    assert router.normalized_csv_fields == (
        "event_time",
        "timezone",
        "inside_local_ip",
        "inside_local_port",
        "inside_global_ip",
        "inside_global_port",
        "outside_global_ip",
        "outside_global_port",
        "protocol",
    )
    assert dhcp.normalized_csv_fields == (
        "ip",
        "hostname",
        "mac",
        "user",
        "department",
        "asset_owner",
    )


def test_nat_schema_accepted_fields_are_frozen_normalized_csv_fields():
    for schema in nat_schema.NAT_SOURCE_SCHEMAS.values():
        assert schema.accepted_fields == frozenset(schema.normalized_csv_fields)
        assert isinstance(schema.accepted_fields, frozenset)


def test_nat_consumed_source_types_match_canonical_nat_schema_keys():
    expected = frozenset({"firewall_log", "router_nat", "dhcp_inventory"})

    assert nat_schema.NAT_CONSUMED_SOURCE_TYPES == expected
    assert nat_schema.NAT_CONSUMED_SOURCE_TYPES == frozenset(nat_schema.NAT_SOURCE_SCHEMAS)


def test_get_nat_schema_normalizes_target_source_type():
    assert nat_schema.get_nat_schema(" Firewall_Log ").source_type == "firewall_log"


def test_nat_schema_optional_fields_are_explicit_per_source_type():
    assert nat_schema.NAT_SOURCE_SCHEMAS["firewall_log"].optional == (
        "timezone",
        "nat_src_ip",
    )
    assert nat_schema.NAT_SOURCE_SCHEMAS["router_nat"].optional == ("timezone",)
    assert nat_schema.NAT_SOURCE_SCHEMAS["dhcp_inventory"].optional == (
        "hostname",
        "mac",
        "user",
        "department",
        "asset_owner",
    )


def test_nat_schema_consumed_fields_are_explicit_for_router_and_dhcp():
    assert nat_schema.NAT_SOURCE_SCHEMAS["router_nat"].consumed_by_nat_trace == (
        "event_time",
        "timezone",
        "inside_local_ip",
        "inside_global_ip",
        "inside_global_port",
        "outside_global_ip",
        "outside_global_port",
        "protocol",
    )
    assert nat_schema.NAT_SOURCE_SCHEMAS["dhcp_inventory"].consumed_by_nat_trace == (
        "ip",
        "hostname",
        "mac",
        "user",
        "department",
        "asset_owner",
    )


def test_nat_schema_rejects_unknown_target_source_type():
    try:
        nat_schema.get_nat_schema("generic_log")
    except ValueError as exc:
        assert "target_source_type must be one of" in str(exc)
    else:
        raise AssertionError("generic_log must not be accepted as a NAT mapping target")
