# Multi-Hop Trace Scenario 002

This synthetic scenario intentionally creates ambiguous NAT Trace results.
The correct behavior is to produce blocker / waiting_customer state rather than a confirmed downstream host fact.

Important values:

- Foreign IOC: `203.0.113.23`
- Public egress IP: `203.0.113.10`
- Router interface: `10.10.0.1`
- Candidates: `192.168.50.23`, `192.168.60.44`
