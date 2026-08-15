# Multi-Hop Trace Scenario 001

## Purpose

This scenario is a synthetic P0 test fixture for TraceUSB. It simulates a multi-hop incident investigation:

1. Upstream bulletin reports a foreign IOC.
2. Boundary firewall logs show communication from an internal router interface to the IOC.
3. Asset inventory identifies the internal IP as a router, not an endpoint.
4. The investigation becomes blocked because downstream NAT details are missing.
5. Customer-provided router NAT logs reveal the real downstream host.
6. DHCP and Windows triage outputs connect the host to a suspicious process.
7. TraceUSB should generate an AI progress note describing current state, blockers, and next actions.

## Expected Investigation Flow

1. Import `01_bulletin.txt`.
2. Import `02_boundary_firewall.csv`.
3. Import `03_asset_inventory.csv`.
4. TraceUSB should create a waiting_customer task because `10.10.0.1` is a router interface.
5. Import `04_customer_answer.md`.
6. Import `05_router_nat.csv`.
7. Import `06_dhcp_inventory.csv`.
8. Import `07_windows_netstat.csv` and `08_windows_processes.csv`.
9. TraceUSB should identify `192.168.50.23 / WIN-FIN-023` as the likely downstream host.

## Important IOC

* Foreign IOC: `203.0.113.23`
* Customer public egress IP: `203.0.113.10`
* Router interface: `10.10.0.1`
* Downstream host: `192.168.50.23`
* Suspicious process: `C:\Users\finance01\AppData\Roaming\svhost\svhost.exe`

## Notes

All data is synthetic and safe for local testing.

