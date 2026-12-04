# Tractus-X EDC 1.0 Industry Core (Bruno)

The Catena-X **Industry Core** end to end on Tractus-X connectors ported to **Eclipse EDC 1.0.0-RC8**: a part type twin
with its PartTypeInformation (CX-0126), the bill of material as planned, serialized parts with the bill of material as
built (CX-0127), Unique ID Push notifications through the receiver's data plane, both ways, the refusals that must
hold, and the Management API v4 and the Digital Twin Registry API beyond what the journey needs. 148 requests,
330 tests, all passing on the local stack.

It runs against [`edc-1.0-stack`](https://github.com/ma3u/tractusx-edc10-stack): three connectors (Bob the provider
`BPNL000000000001`, Alice the consumer `…02`, Charlie the partner `…03`), IdentityHub and IssuerService 1.0, BDRS,
siglet with `tx-data-proxy` as data plane, and the Digital Twin Registry 0.12. All keys and secrets are local test
values.

![Bruno click path](https://raw.githubusercontent.com/ma3u/tractusx-edc10-stack/main/docs/screenshots/bruno-click-path.gif)

## Start

```bash
cd ../../edc-1.0-stack && ./stack.sh up && cd -       # about 2 minutes
bru run --env edc10-local --sandbox safe -r            # the whole collection, about 110 s
```

In the Bruno app (3.x): open this folder as a collection, select the environment **edc10-local** (top right), then
**Runner → Run 148 Requests**, or send the requests one by one in order. Every request explains itself in its
**Docs** tab; **Tests** shows what it checked.

Before you start, read the collection's *Overview* (click the collection's name): roles, journey, what each folder
tests, the words (twin, specificAssetId, EDR, `Edc-Bpn`) and the acronyms of all collections.

## The folders

| Folder | Requests | What it shows | Runs on its own |
|---|---|---|---|
| `00-Preflight` | 2 | the registry answers; all three connectors have a pull data plane | yes |
| `01-Provide` | 10 | Bob: submodel, registry and submodel assets, access policies (Alice; Alice and Charlie), usage policies, offers, the twin | yes, starts a run |
| `02-Consume` | 11 | Alice: registry in Bob's catalog, contract (EDR), twin by part number, submodel from the twin, contract, data | after 01 |
| `03-Refusals` | 8 | no or forged token, unknown twin, wrong twin type, hidden ids, unshared partner, wrong purpose, unpublished asset | after 01, 02 |
| `04-Partner` | 7 | Charlie: registry yes, submodel no; claiming Alice's BPN finds nothing | after 01 |
| `05-BOM-as-planned` | 8 | SingleLevelBomAsPlanned and UsageAsPlanned; Alice follows the BOM down and up | after 01, 02 |
| `06-Serialized-parts` | 13 | SerialPart, BomAsBuilt, UsageAsBuilt; lookup by part and serial number | after 01, 02 |
| `07-Cleanup` | 18 | twins, offers and policies removed; assets with agreements kept (409) | after 01–06 |
| `08-Negotiation-step-by-step` | 28 | Management API v4 without the EDR shortcut: negotiation, agreement, transfer, terminate, retire | yes |
| `09-Registry-API` | 16 | the rest of the AAS Registry API: PUT, submodel descriptors, asset links, lookup by link, authorization | yes |
| `10-Unique-ID-Push` | 27 | Industry Core notifications: Bob pushes connect-to-parent to Alice's inbox, Alice connect-to-child to Bob's, through the receiver's data plane; 409, 403, 422, 400, 401, unseen by Charlie, wrong purpose | yes |

01 creates fresh ids for a run (twin, part number, assets, policies), so the collection can run again and again. If a
run stopped half way, send `07-Cleanup` once; otherwise the next `01-Provide` can meet the leftovers (409).

**Request by request:** send the folders in order. A request that needs a value from an earlier one says which one
(for example "No registry token yet: send 02-Consume/04 first."). Bruno keeps those values per app session, not on disk.

## Tags: run a part of it

Every request carries tags. The Runner has **Include tags** and **Exclude tags**; the CLI has `--tags` and
`--exclude-tags`. The combinations below run on their own and pass:

| You want | Runner | CLI | Requests |
|---|---|---|---|
| Is the stack up? | include `smoke` | `--tags=smoke` | 2 |
| The self-contained folders 08, 09 and 10 | include `standalone` | `--tags=standalone` | 71 |
| The Industry Core journey (00–07) | exclude `standalone` | `--exclude-tags=standalone` | 77 |
| Everything but the refusals | exclude `negative` | `--exclude-tags=negative` | 126 |
| Health check plus 08, 09 and 10 | include `smoke`, `standalone` | `--tags=smoke,standalone` | 73 |

| Tag | Meaning |
|---|---|
| `smoke` | 00-Preflight: the stack answers |
| `journey` / `standalone` | 00–07 depend on each other / 08, 09 and 10 need nothing else |
| `positive` / `negative` | it must work / it must be refused or stay hidden |
| `cx-0126` / `cx-0127` | Industry Core: Part Type / Serialized Part |
| `unique-id-push` | 10: Unique ID Push (Industry Core KIT, API 2.1.0) |
| `cleanup` | 07-Cleanup |
| `edc`, `dtr`, `dataplane`, `submodel-server`, `inbox` | the component the request talks to (`inbox`: the stack's `uniqueid-inbox`) |

A tag that selects the middle of the journey (`cx-0127`, `negative` on their own) needs `01-Provide` and `02-Consume`
first; run those, then the tag.

## Auth

The connectors' Management API key is set **once**, on the collection (*Collection settings → Auth*: API Key,
`X-Api-Key: {{connector_api_key}}`). Folders and the requests to a Management API inherit it (*Auth: inherit*).
Requests to the registry, the data plane and the submodel server have **no** auth: the data plane wants the EDR token
(`Authorization`, set per request), and the registry is called directly as Bob (`Edc-Bpn`) or through the data plane.

To run against another connector, change `connector_api_key` in the environment; nothing else.

## The environment

`environments/edc10-local.yml`, all addresses on `127.0.0.1` (the stack binds its ports to `127.0.0.1`, and Bruno
resolves `localhost` to `::1` first):

| Variable | Value | What |
|---|---|---|
| `provider_mgmt`, `consumer_mgmt`, `partner_mgmt` | `:19181`, `:29181`, `:39181` `/management/v4` | the three Management APIs |
| `provider_dsp`, `*_did`, `*_bpn` | | Bob's DSP endpoint inside the stack, the DIDs and BPNs |
| `dtr_api` | `:14243/api/v3` | Bob's registry, directly |
| `dataplane_public` | `:19190` | the data plane; the scripts rewrite the stack-internal `tx-data-proxy:8080` to it |
| `data_server` | `:19080` | Bob's submodel server |
| `connector_api_key` | `password` | local test value |

## Change it

The request files are **generated**: edit `tools/generate.py`, then `python3 tools/generate.py .`. The generator
writes only what changed (the Bruno app watches the files), sets the tags (`FOLDER_TAGS`, `NEGATIVE`) and the auth,
and removes requests it no longer writes. The collection's *Overview* is `opencollection.yml` (by hand).

The OpenAPI specs of the APIs this collection calls (Management API v4 4.4.0, AAS Registry SSP-001, Submodel
SSP-003, IdentityHub, ICHub) are in the [Bruno workspace](https://github.com/ma3u/tractusx-bruno-workspace) (`specs/`): open it with *Open Workspace* and they show in the **API Specs** panel.

## Troubleshooting

| Symptom | Fix |
|---|---|
| connection refused | `stack.sh up`; the environment must be `edc10-local` |
| `01-Provide` answers 409 | a run stopped before its cleanup: send `07-Cleanup`, then run again |
| "No … yet: send … first" | the request needs an earlier one in this app session; send that one |
| a negotiation is TERMINATED in 02 | BDRS was recreated: `./stack.sh bdrs` in the stack |
| no data plane in 00/02 | `./stack.sh dataplanes` in the stack |

More in the stack's [demo runbook](https://github.com/ma3u/tractusx-edc10-stack/blob/main/DEMO-RUNBOOK.md) and
[Industry Core doc](https://github.com/ma3u/tractusx-edc10-stack/blob/main/docs/industry-core-on-edc10.md).

## The other collections

Read them in this order: [onboarding and identity](https://github.com/ma3u/tractusx-edc10-onboarding) (who the
participants are), [data exchange](https://github.com/ma3u/tractusx-edc10-data-exchange) (one exchange, step by
step), then this one.

## License

Apache-2.0. Local test values only; do not reuse them anywhere else.
