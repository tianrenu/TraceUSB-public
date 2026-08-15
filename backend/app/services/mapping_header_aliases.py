from __future__ import annotations

import re


HEADER_ALIASES: dict[str, dict[str, tuple[str, ...]]] = {
    "firewall_log": {
        "event_time": (
            "event_time",
            "time",
            "timestamp",
            "date_time",
            "访问时间",
            "事件时间",
            "时间",
        ),
        "src_ip": (
            "src_ip",
            "source_ip",
            "source address",
            "src",
            "源地址",
            "源IP",
        ),
        "src_port": ("src_port", "source_port", "源端口"),
        "dst_ip": (
            "dst_ip",
            "destination_ip",
            "destination address",
            "dst",
            "目的地址",
            "目的IP",
        ),
        "dst_port": ("dst_port", "destination_port", "目的端口"),
        "protocol": ("protocol", "proto", "协议"),
        "nat_src_ip": (
            "nat_src_ip",
            "translated_src_ip",
            "nat源地址",
            "NAT后地址",
            "转换后源地址",
        ),
    },
    "router_nat": {
        "event_time": ("event_time", "time", "timestamp", "事件时间", "时间"),
        "inside_local_ip": (
            "inside_local_ip",
            "local_ip",
            "inside local",
            "内网IP",
            "内部本地地址",
        ),
        "inside_local_port": (
            "inside_local_port",
            "local_port",
            "内网端口",
            "内部本地端口",
        ),
        "inside_global_ip": (
            "inside_global_ip",
            "global_ip",
            "inside global",
            "公网IP",
            "转换后地址",
        ),
        "inside_global_port": (
            "inside_global_port",
            "global_port",
            "公网端口",
            "转换后端口",
        ),
        "outside_global_ip": (
            "outside_global_ip",
            "remote_ip",
            "外部地址",
            "对端地址",
        ),
        "outside_global_port": (
            "outside_global_port",
            "remote_port",
            "外部端口",
            "对端端口",
        ),
        "protocol": ("protocol", "proto", "协议"),
    },
    "dhcp_inventory": {
        "ip": ("ip", "ip_address", "host_ip", "地址", "主机IP"),
        "hostname": ("hostname", "host", "computer_name", "主机名", "资产名称"),
        "mac": ("mac", "mac_address", "物理地址", "MAC地址"),
        "user": ("user", "username", "owner_user", "用户", "使用人"),
        "department": ("department", "dept", "部门"),
        "asset_owner": ("asset_owner", "owner", "负责人", "资产负责人"),
    },
}


def normalize_header(value: str) -> str:
    stripped = str(value or "").replace("\ufeff", "").strip().lower()
    return re.sub(r"[\s_\-:：/\\()\[\]{}.,，。]+", "", stripped)


def aliases_for_source_type(source_type: str) -> dict[str, tuple[str, ...]]:
    return HEADER_ALIASES.get(source_type, {})
