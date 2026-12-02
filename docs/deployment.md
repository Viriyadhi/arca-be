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

## Proposed deployment for the frontend and API

Use one public HTTPS hostname for the built frontend and Django API. The
frontend calls relative `/api/` URLs and uses same-origin cookies. Vite's
development proxy does not ship with the production build.

1. Build the frontend with `npm ci` and `npm run build` in the frontend checkout.
   Serve the resulting `dist/` from a production web server. Use `index.html` as
   a fallback for client-side routes, with `/api/` routed separately to Django.
2. Test the static site and API together through a private entry point. Verify
   login, logout, CSRF, permissions and representative uploads and downloads.
3. If the private WAN IPv4 constraint still applies and direct hosting is
   unavailable, one candidate is a public VPS that serves `dist/` and forwards
   `/api/` to a Django production service on Debian over Tailscale. Restrict
   access to that upstream to the gateway. A managed tunnel is another candidate
   if its request limits fit the required transfers.
4. Point the custom hostname at the chosen public entry point and configure its
   HTTPS certificate. Verify Django host and cookie settings, handling of the
   client IP behind the proxy, and the required transfer sizes and timeouts.
   Keep Django admin, SSH and MySQL private.

This is a proposal. The hostname and public route are still open decisions.

### Public gateway security checks — proposed

- Terminate TLS at the gateway and serve the frontend and `/api/` on the same
  hostname. Serve only the intended public routes and keep Django admin, SSH,
  MySQL and any proxy management UI private. Restrict the Debian application
  listener to the private path and grant access only to the gateway.
- Run Django under a production application server with `DEBUG=False`, private
  secrets, the exact allowed hostname, and secure session and CSRF cookies.
  Configure Django to trust HTTPS and client IP information only from the
  gateway. The gateway should replace incoming forwarding headers. Verify that
  the login limiter sees the real client address and that clients cannot choose
  the address used by the limiter.
- Run Django's production deployment check, then test from outside the tailnet
  with disposable accounts. Verify HTTPS, login and logout, unauthenticated
  and cross-account access denial, and denial of access to admin. Test transfers
  near the intended file size through the gateway and verify certificate renewal.

[Django deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)

[Vite production builds and static deployment](https://vite.dev/guide/static-deploy.html)

### Public demo addresses without a domain purchase — proposed

- A [Cloudflare Pages address](https://developers.cloudflare.com/pages/get-started/direct-upload/)
  such as `arca-demo.pages.dev` can serve the built frontend. Login and file
  transfers still require routing `/api/` to Django.
- [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel) can
  give a full demo a public HTTPS address under `ts.net` by forwarding to a web
  service that serves the frontend and routes `/api/` to Django. Visitors can
  use a browser without installing Tailscale. Funnel has fixed bandwidth
  limits, so evaluate it with disposable data before relying on it for NAS use.
- An organization that already owns a domain can grant Arca a subdomain. The
  subdomain still needs a reachable HTTPS entry point.

### Tamkang University hostname — eligibility unconfirmed

Tamkang's [DNS request form](https://ipc.tku.edu.tw/Download.aspx?dir=Archive&file=D1-0E-F2-3B-06-4E-A5-12-44-C9-48-1B-F1-3D-DF-49.pdf&filename=FKNX08-DNS&sn=799)
reserves direct university DNS requests for first- and second-level units and
directs labs, projects, and individuals to their unit's subdomain. The
[CSIE department lists a lab hostname](https://www.csie.tku.edu.tw/csie/?page_id=4229)
under `csie.tku.edu.tw`. Ask the
[department office](https://www.csie.tku.edu.tw/csie/?page_id=298) whether it
can sponsor a final-year project hostname. Confirm permitted off-campus DNS
targets and HTTPS certificate arrangements with
[Network Management](https://www.ipc.tku.edu.tw/ipc/?page_id=669) before
choosing a gateway. Capstone eligibility, off-campus hosting permission, and
fees are unconfirmed.

## Direct hosting check

Run this read-only check in the Debian server's SSH session:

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
