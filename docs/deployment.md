# Deployment and public-access planning

[Back to README](../README.md)

Planning record from the 2026-10-09/13 discussion. No ingress provider or route
is selected by this document. Network observations and provider limits below
are dated evidence and need a live check before deployment decisions.
Keep SSH and MySQL private; application implementation does not authorize
network, firewall, DNS or public-exposure changes.

## Agreed requirements and documentation workflow

- Users must be able to access Arca's planned web interface, including upload
  and file management, through the public internet over HTTPS.
- SSH and MySQL remain private. HTTPS must be accompanied by application
  authentication and per-user file permissions.
- Keep the README summary and this detailed plan aligned. Record proposals
  here as **Proposed**; mark a decision **Agreed** only
  after user approval. Mark configuration **Implemented and verified** only
  after applying it and checking the actual result. Do not record secrets.
- No ingress method, DNS provider, domain, proxy, or certificate setup has
  been selected. This planning work has made no live networking changes.

## Evidence and unresolved checks

The supplied router screenshot shows a private WAN IPv4 address in the
`10.0.0.0/8` range. This establishes upstream NAT, but does not distinguish
ISP carrier-grade NAT from another upstream router. Forwarding ports on that
router alone will not establish public IPv4 access through upstream NAT.
The screenshot also shows IPv6; the Debian server's public IPv6 address,
default route, and inbound reachability have not been verified.

## Proposed components and routes — not yet agreed

| Component | Proposed role | Constraint |
| --- | --- | --- |
| Domain and public DNS | Give users a hostname and resolve it to the chosen public entry point. | DNS does not create an inbound network route. A changing public address may need dynamic DNS. |
| Nginx Proxy Manager | Terminate HTTPS, manage certificates, and reverse proxy requests to the application. | Requires a reachable entry point; it does not bypass upstream NAT. Keep its administration interface private. |
| Direct hosting | Route public traffic to the server over suitable public IPv4 or IPv6. | Verify addressing, router control, and firewall reachability first. IPv6-only hosting does not serve IPv4-only clients directly. |
| Public gateway over Tailscale | A public gateway terminates HTTPS and forwards web traffic over a private Tailscale connection to Debian. | An external gateway adds cost and operations; it is a candidate, not a requirement. |
| Public tunnel service | An outbound tunnel carries requests from a public entry point to Debian without inbound port forwarding. | Compare upload sizes, request timeouts, bandwidth, hostname rules, and service terms against NAS use before choosing. |

The proposed request flow is: DNS resolves the hostname to a public entry
point; the browser connects there using HTTPS; the entry point forwards web
requests to Arca. Where that entry point runs depends on the route selected.

Cloudflare Tunnel is one tunnel candidate, separate from merely using
Cloudflare DNS. Its published upload limits currently include 100 MB per
request on Free and Pro plans; this needs evaluation for NAS uploads rather
than assuming the service fits. Reading Cloudflare's SSL explanation does not
commit the project to using Cloudflare services.

Next read-only check, run in the Debian server's SSH session:

```bash
ip -6 addr show scope global
ip -6 route show default
```

`-6` selects IPv6. Inspect address prefixes and interfaces: `scope global`
can include private IPv6 addresses, so the output alone does not prove public
reachability. Do not open ports or publish DNS during this check.

## Sources

- [Cloudflare: SSL and TLS](https://www.cloudflare.com/learning/ssl/what-is-ssl/)
- [Cloudflare: DNS](https://www.cloudflare.com/learning/dns/what-is-dns/)
- [Nginx Proxy Manager guide](https://nginxproxymanager.com/guide/)
- [RFC 1918: private IPv4 address space](https://www.rfc-editor.org/rfc/rfc1918.html)
- [Cloudflare Tunnel for public applications](https://developers.cloudflare.com/tunnel/)
- [Cloudflare upload limits](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-413/)
