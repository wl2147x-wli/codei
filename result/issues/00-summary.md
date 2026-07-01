# Known Issues Summary

## ND 10-Option Limit

RFC 4861 §6.3.4 — Violates MUST

Introduced by a9643ea (2017-04-21) in `freebsd/netinet6/nd6.c`

## Proxy NA — No Random Delay

RFC 4861 §7.2.8 — Violates SHOULD

Introduced by a9643ea (2017-04-21) in `freebsd/netinet6/nd6_nbr.c`

## Proxy NA — No Unsolicited NA

RFC 4861 §7.2.6 — Omitting MAY

Introduced by a9643ea (2017-04-21) in `freebsd/netinet6/nd6_nbr.c`

## Fragment Chain Not Walked

RFC 8200 §4, §4.5 — Violates MUST

Initial DPDK import (all versions) in `dpdk/lib/ip_frag/rte_ip_frag.h`

## No DHCPv6 Support

RFC 8415 — Feature gap

Never implemented

## MLD Misrouted via KNI

RFC 2710 — Functional failure

Introduced by f069dcd (2024-10-17) in `lib/ff_dpdk_if.c`

