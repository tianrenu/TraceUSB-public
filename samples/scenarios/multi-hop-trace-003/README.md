# Multi-Hop Trace Scenario 003

This synthetic lab combines multi-subnet NAT ambiguity with Web/Auth and Linux triage evidence.
The correct behavior is to keep ambiguous downstream host attribution blocked, keep Web/Auth and Linux findings as hypotheses, and avoid any confirmed compromise conclusion.

Important values:

- Foreign IOC: `203.0.113.23`
- Public egress IP: `203.0.113.10`
- Router interface: `10.10.0.1`
- NAT candidates: `192.168.50.23`, `192.168.70.10`
- Web/Auth source: `198.51.100.77`
- Linux outbound candidate: `203.0.113.210`
