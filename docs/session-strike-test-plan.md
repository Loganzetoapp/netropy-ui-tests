# Session Strike test plan (T23)

Written 2026-11-12 against NTG 5.0.16 (unit .135). Session Strike is the
stateful L7 module: a Client port opens connections to a Server port and
the unit reports connections, not frames.

## What the product does (mapped on throwaway drafts, nothing started)

| Area | 5.0.16 behaviour |
|---|---|
| Create | "New Testbed" dialog, module radio "Session Strike", default name `ST-01` |
| Editor | 3 steps: Network & Port Configuration, Streams, Traffic and Load Profile. Same stepper and bottom bar (Save, Start) as Traffic Engine |
| Ports | one or two; each has a role, Client or Server. With two on, setting one role flips the other. IP + prefix (/25 to /32) and an optional gateway per port |
| Streams | **one per testbed**: HTTP, HTTPS, FTP, SMTP or QUIC. "Add Stream" is disabled once it exists |
| Stream fields | Concurrent, Max req, File size + unit, Randomize on all; Method + Path on HTTP/HTTPS/FTP; Keep-alive on HTTP/HTTPS; Certificate, Key, TLS on HTTPS; FTP user/pass; SMTP EHLO, MAIL FROM, RCPT TO, Hostname. Behind the Advanced switch: Port, V-Hosts, Think, Ramp (not QUIC), Delay |
| One port | a lone Client gets a "Target IP" field (external server); a lone Server only listens |
| Run length | "Set duration" + amount and unit, or until stopped. "Connection sampling" on by default |
| Stored config | `feature: session-strike`, `duration-sec`, `stream[0].profile`, `.client{...}`, `.server{...}`, each side's `port-id` |
| Saved run | summary carries `connections-total`, `-completed`, `-failed`, `connection-error-pct`, `connections-peak`, `avg-cps`, and the same under `server` (from the Controller's `/openapi.json`; **not yet seen on a real run**) |

## What is tested

| Test | Kind | Checks | Status |
|---|---|---|---|
| `tests/t0_library/test_t0_session_strike_library.py` (13) | hardware-free | every library method against the real editor; what the unit stored, read back through the API | passing on 5.0.16 |
| `test_t23_ss_case_names.py` (6) | hardware-free | testbed names fit 15 chars and differ; every protocol has options and addresses | passing |
| `test_t23_ss_two_port.py` (5) | stateful | Client to Server, one case per protocol, 50 s: saved, verdict pass, connections opened. Skipped on a unit whose only ports go through the WAN emulator (.135): the WAN file's clean path covers it there | written, **never run** |
| `test_t23_ss_single_port.py` (5) | stateful | lone Client to `SS_TARGET_IP`: starts, ends on its own, saved; connection counts recorded only | written, **never run** |
| `test_t23_ss_wan.py` (10) | stateful | two ports through the WAN emulator, clean path and 10 ms delay: as two-port, plus the emulator carried frames both ways on the path | written, **never run** |

The stream options and addresses are the ones in the 3.5.15 scripts
(`Session_Strike.zip`), kept in `tests/t23_session_strike/cases.py`.

## Before the stateful cases can be trusted

1. **One real run.** Start a two-port HTTP case and compare what the Stats
   page and `/runs` actually show with what `RunPage` waits for and
   `run_metrics.session_strike_checks` reads. Both were built from the API
   schema, not from a run.
2. **Pass criteria.** Connections opened is enforced; failed connections
   and error % are only recorded. Decide the threshold (zero failures? a
   percentage?), the same open question as the frame-loss threshold.
3. **Single-port target.** The old scripts point the Client at its own
   address (`10.10.10.100`). What is the external server meant to be, and
   should a run with no answering server pass or fail?
4. **Two-port subnets.** Four of the old two-port scripts put the ports on
   different subnets (`10.10.10.10/30`, `20.20.20.20/29`) with no gateway.
   Confirm that is intended to connect.

## Gaps worth adding next

| Gap | Test type |
|---|---|
| Field validation: Concurrent 0 / huge, File size 0, bad Target IP, bad port number, prefix edge cases | hardware-free |
| Method variants (POST, PUT, DELETE, HEAD; FTP RETR), Keep-alive on, TLS off on HTTPS, Randomize | stateful, extend `cases.py` |
| Load scaling: Concurrent 1 / 100 / 10 000, File size B to GB, V-Hosts > 1 | stateful |
| Advanced timing: Think, Ramp, Delay change the measured connection rate as set | stateful |
| Lone Server port (listens, no client) | stateful |
| WAN impairments beyond delay: loss (connections retry or fail?), bandwidth cap (goodput follows the cap) | stateful, on the WAN bench |
| Lifecycle: stop mid-run, restart, edit while active, clone, export/import an SS testbed | stateful, mirrors T10 |
| Run until stopped, then Stop | stateful |
