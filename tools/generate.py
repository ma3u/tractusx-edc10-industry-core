"""Generates this Bruno (OpenCollection YAML) collection: python3 tools/generate.py . (overwrites the request files)."""
import os
import re
import sys
import textwrap

OUT = sys.argv[1]
MGMT_CTX = '"https://w3id.org/edc/connector/management/v2"'
POLICY_CTX = '''[
      "https://w3id.org/catenax/2025/9/policy/odrl.jsonld",
      "https://w3id.org/catenax/2025/9/policy/context.jsonld",
      "https://w3id.org/edc/connector/management/v2"
    ]'''
API_KEY = [("X-Api-Key", "{{connector_api_key}}")]
PTI = "urn:samm:io.catenax.part_type_information:1.0.0#PartTypeInformation"


def block(text, indent):
    pad = " " * indent
    return "\n".join(pad + line if line.strip() else "" for line in textwrap.dedent(text).strip("\n").splitlines())


def prose(text):
    """Join hard-wrapped lines into one line per paragraph: Bruno's Docs tab renders every newline as a break.

    Lists, tables, headings, quotes, lines that start with a bold label and code blocks keep their lines."""
    out, fence = [], False
    for line in textwrap.dedent(text).strip("\n").splitlines():
        s = line.strip()
        prev = out[-1].strip() if out else ""
        if s.startswith("```"):
            fence = not fence
        elif (not fence and s and prev and not prev.startswith(("|", "#", "```"))
              and not s.startswith(("-", "*", "|", "#", ">")) and not re.match(r"\d+\.\s", s)):
            out[-1] = out[-1].rstrip() + " " + s
            continue
        out.append(line)
    return "\n".join(out)


def request(folder, seq, name, method, url, *, headers=(), body=None, before=None, after=None, tests=None, docs=""):
    lines = ["info:", f"  name: {seq:02d}-{name}", "  type: http", f"  seq: {seq}", "", "http:", f"  method: {method}",
             f'  url: "{url}"']
    if headers:
        lines.append("  headers:")
        for k, v in headers:
            lines += [f"    - name: {k}", f'      value: "{v}"']
    if body is not None:
        lines += ["  body:", "    type: json", "    data: |-", block(body, 6)]
    scripts = [("before-request", before), ("after-response", after), ("tests", tests)]
    if any(code for _, code in scripts):
        lines += ["", "runtime:", "  scripts:"]
        for kind, code in scripts:
            if code:
                lines += [f"    - type: {kind}", "      code: |-", block(code, 8)]
    lines += ["", "settings:", "  encodeUrl: false", "  timeout: 0", "  followRedirects: true", "  maxRedirects: 5", "",
              "docs: |-", block(prose(docs), 2), ""]
    path = os.path.join(OUT, folder, f"{seq:02d}-{name}.yml")
    with open(path, "w") as f:
        f.write("\n".join(lines))


def folder(name, seq, docs):
    os.makedirs(os.path.join(OUT, name), exist_ok=True)
    with open(os.path.join(OUT, name, "folder.yml"), "w") as f:
        f.write("\n".join(["info:", f"  name: {name}", "  type: folder", f"  seq: {seq}", "", "request: {}", "", "docs:",
                           "  content: |-", block(prose(docs), 4), "  type: text/markdown", ""]))


def need(var, hint):
    return f'if (!bru.getVar("{var}")) {{\n  throw new Error("{hint}");\n}}'


def policy(pid, action, constraints):
    items = ",\n".join("        " + c for c in constraints)
    return f'''{{
  "@context": {POLICY_CTX},
  "@type": "PolicyDefinition",
  "@id": "{{{{{pid}}}}}",
  "policy": {{
    "@type": "Set",
    "@id": "{{{{{pid}}}}}",
    "permission": [
      {{
        "action": "{action}",
        "constraint": [ {{ "and": [
{items}
        ] }} ]
      }}
    ]
  }}
}}'''


MEMBERSHIP = '{ "leftOperand": "Membership", "operator": "eq", "rightOperand": "active" }'
FRAMEWORK = '{ "leftOperand": "FrameworkAgreement", "operator": "eq", "rightOperand": "DataExchangeGovernance:1.0" }'


def purpose(p):
    return '{ "leftOperand": "UsagePurpose", "operator": "isAnyOf", "rightOperand": ["%s"] }' % p


def edr_request(offer_var, asset_var, purpose_id, dsp="{{provider_dsp}}"):
    return f'''{{
  "@context": {POLICY_CTX},
  "@type": "ContractRequest",
  "counterPartyAddress": "{dsp}",
  "protocol": "dataspace-protocol-http:2025-1",
  "policy": {{
    "@id": "{{{{{offer_var}}}}}",
    "@type": "Offer",
    "assigner": "{{{{provider_did}}}}",
    "target": "{{{{{asset_var}}}}}",
    "permission": [
      {{
        "action": "use",
        "constraint": [ {{ "and": [
          {MEMBERSHIP},
          {FRAMEWORK},
          {purpose(purpose_id)}
        ] }} ]
      }}
    ]
  }}
}}'''


def wait_edr(prefix):
    return f'''// Negotiation and transfer take a few seconds: ask the consumer connector again, up to 20 times, 2 s apart.
function pick(rows) {{
  if (Array.isArray(rows) && rows.length > 0) {{
    bru.setVar("{prefix}_transfer_id", rows[0].transferProcessId);
    bru.setVar("{prefix}_agreement_id", rows[0].agreementId);
    return true;
  }}
  return false;
}}
let attempt = 1;
let ready = pick(res.getBody());
while (!ready && attempt < 20) {{
  await bru.sleep(2000);
  attempt += 1;
  const r = await bru.sendRequest({{
    method: "POST",
    url: bru.getEnvVar("consumer_mgmt") + "/edrs/request",
    headers: {{ "X-Api-Key": bru.getEnvVar("connector_api_key"), "Content-Type": "application/json" }},
    data: {{
      "@context": [ "https://w3id.org/edc/connector/management/v2" ],
      "@type": "QuerySpec",
      "filterExpression": [ {{ "@type": "Criterion", "operandLeft": "contractNegotiationId", "operator": "=", "operandRight": bru.getVar("{prefix}_negotiation_id") }} ]
    }}
  }});
  ready = pick(r && r.data);
}}
bru.setVar("{prefix}_poll_attempt", attempt);
bru.setVar("{prefix}_edr_ready", ready ? "yes" : "no");'''


def find_edr(prefix, asset_var, steps):
    """Pre-request script: find this run's EDR when the earlier steps did not set it in this session."""
    return f'''// Bruno keeps runtime variables per session. When this request is sent on its own, find the EDR here:
// by the negotiation of {steps}, or else by this run's asset id.
if (!bru.getVar("{prefix}_transfer_id")) {{
  const by = bru.getVar("{prefix}_negotiation_id")
    ? {{ field: "contractNegotiationId", value: bru.getVar("{prefix}_negotiation_id") }}
    : (bru.getVar("{asset_var}") ? {{ field: "assetId", value: bru.getVar("{asset_var}") }} : null);
  if (!by) {{
    throw new Error("No EDR for this run yet: run 01-Provide and then {steps} first (or Runner → Run the collection).");
  }}
  // a negotiation started a moment ago may not have produced its EDR yet: ask up to 20 times, 2 s apart
  let rows = [];
  for (let attempt = 1; attempt <= 20 && rows.length === 0; attempt++) {{
    if (attempt > 1) {{ await bru.sleep(2000); }}
    const r = await bru.sendRequest({{
      method: "POST",
      url: bru.getEnvVar("consumer_mgmt") + "/edrs/request",
      headers: {{ "X-Api-Key": bru.getEnvVar("connector_api_key"), "Content-Type": "application/json" }},
      data: {{
        "@context": [ "https://w3id.org/edc/connector/management/v2" ],
        "@type": "QuerySpec",
        "sortField": "createdAt",
        "sortOrder": "DESC",
        "filterExpression": [ {{ "@type": "Criterion", "operandLeft": by.field, "operator": "=", "operandRight": by.value }} ]
      }}
    }});
    rows = (r && Array.isArray(r.data)) ? r.data : [];
  }}
  if (rows.length === 0) {{
    throw new Error("No EDR found for " + by.field + " " + by.value + ": send {steps} first.");
  }}
  bru.setVar("{prefix}_transfer_id", rows[0].transferProcessId);
  bru.setVar("{prefix}_agreement_id", rows[0].agreementId);
}}'''


def edr_query(prefix):
    return f'''{{
  "@context": [ {MGMT_CTX} ],
  "@type": "QuerySpec",
  "filterExpression": [
    {{ "@type": "Criterion", "operandLeft": "contractNegotiationId", "operator": "=", "operandRight": "{{{{{prefix}_negotiation_id}}}}" }}
  ]
}}'''


def catalog_body(criteria, dsp="{{provider_dsp}}"):
    return f'''{{
  "@context": [ {MGMT_CTX} ],
  "@type": "CatalogRequest",
  "counterPartyAddress": "{dsp}",
  "counterPartyId": "{{{{provider_did}}}}",
  "protocol": "dataspace-protocol-http:2025-1",
  "querySpec": {{
    "@type": "QuerySpec",
    "filterExpression": [
      {criteria}
    ]
  }}
}}'''


os.makedirs(os.path.join(OUT, "environments"), exist_ok=True)

# ---------------------------------------------------------------------------------------------------------------- 00
folder("00-Preflight", 1, """
# 00 · Preflight: is the Industry Core stack up?

Bob's **Digital Twin Registry** answers, and both connectors have their data planes: siglet for pull transfers
(`HttpData-PULL`). The wallets were checked by the data exchange collection; this one is about the twins.
""")
request("00-Preflight", 1, "The registry answers", "GET", "{{dtr_api}}/shell-descriptors",
        headers=[("Edc-Bpn", "{{provider_bpn}}")],
        tests='''test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("an AAS registry page (result + paging_metadata)", function () {
  expect(res.getBody()).to.have.property("result");
  expect(res.getBody()).to.have.property("paging_metadata");
});''',
        docs="""
**Who:** Bob → his own Digital Twin Registry, directly (`GET /api/v3/shell-descriptors`, `localhost:14243`).

**What:** the registry is the Industry Core's index: one **digital twin** (AAS shell descriptor) per part type or part,
with the ids partners search by and the **submodels** that hold the data.

**Look at:** `Edc-Bpn` names the caller. Bob's own BPN is the owning tenant, so he sees everything.
""")
request("00-Preflight", 2, "Both connectors have a pull data plane", "GET", "{{provider_mgmt}}/dataplanes",
        headers=API_KEY,
        after='''const r = await bru.sendRequest({
  method: "GET",
  url: bru.getEnvVar("consumer_mgmt") + "/dataplanes",
  headers: { "X-Api-Key": bru.getEnvVar("connector_api_key") }
});
bru.setVar("consumer_dataplanes", JSON.stringify(r && r.data));''',
        tests='''test("provider: status 200", function () { expect(res.getStatus()).to.equal(200); });
test("provider: a data plane for HttpData-PULL", function () { expect(JSON.stringify(res.getBody())).to.contain("HttpData-PULL"); });
test("consumer: a data plane for HttpData-PULL", function () { expect(bru.getVar("consumer_dataplanes")).to.contain("HttpData-PULL"); });''',
        docs="""
**Who:** Bob and Alice → their connectors (`GET /v4/dataplanes`).

**What:** EDC 1.0 ships no data plane. Each connector has **siglet** registered over Data Plane Signaling; it issues
(provider) and caches (consumer) the access tokens of pull transfers. `tx-data-proxy` serves the data behind it.
""")

# ---------------------------------------------------------------------------------------------------------------- 01
folder("01-Provide", 2, """
# 01 · Provide: Bob publishes a part type the Industry Core way

**Actor: provider Bob** (`BPNL000000000001`).

```
submodel server   PartTypeInformation 1.0.0  (urn:uuid:<submodel>)
      ▲
asset ic-pti-<run>  ── usage: cx.core.industrycore:1 ──────┐
asset ic-dtr-<run>  ── usage: cx.core.digitalTwinRegistry:1 ┼─ access: Alice's BPN only
      │                                                     │
      ▼                                                     ▼
Digital Twin Registry                                  2 contract definitions = 2 offers
  twin urn:uuid:<twin>  digitalTwinType=PartType, manufacturerPartId (for Alice),
                        customerPartId (for another customer only)
  └─ submodel descriptor PartTypeInformation → href + "id=ic-pti-<run>;dspEndpoint=<Bob's DSP>"
```

Every run creates fresh ids, so the collection can run again and again.
""")
request("01-Provide", 1, "Store the PartTypeInformation submodel", "POST", "{{data_server}}/{{submodel_id}}",
        body='''{
  "catenaXId": "{{twin_id}}",
  "partTypeInformation": {
    "manufacturerPartId": "{{part_id}}",
    "nameAtManufacturer": "Sensor housing",
    "partClassification": [
      { "classificationStandard": "IEC", "classificationID": "61360-2:2012", "classificationDescription": "Generic part classification" }
    ]
  },
  "partSitesInformationAsPlanned": [
    { "catenaXsiteId": "BPNS000000000001", "function": "production", "functionValidFrom": "2026-01-01T00:00:00.000Z" }
  ]
}''',
        before='''// Fresh ids for every run, so the collection can be run again and again.
const run = Date.now().toString(36);
const hex = function (n) { let s = ""; while (s.length < n) s += Math.floor(Math.random() * 16).toString(16); return s; };
const uuid = function () { return hex(8) + "-" + hex(4) + "-4" + hex(3) + "-a" + hex(3) + "-" + hex(12); };
// base64url without padding: how the AAS API wants ids in paths and asset ids in lookups
const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
const b64url = function (text) {
  const bytes = unescape(encodeURIComponent(text));
  let out = "";
  for (let i = 0; i < bytes.length; i += 3) {
    const a = bytes.charCodeAt(i), b = bytes.charCodeAt(i + 1), c = bytes.charCodeAt(i + 2);
    out += B64[a >> 2] + B64[((a & 3) << 4) | (b >> 4)];
    if (i + 1 < bytes.length) out += B64[((b & 15) << 2) | (c >> 6)];
    if (i + 2 < bytes.length) out += B64[c & 63];
  }
  return out;
};
const twin = "urn:uuid:" + uuid();
const part = "IC-PART-" + run.toUpperCase();
bru.setVar("run_id", run);
bru.setVar("twin_id", twin);
bru.setVar("twin_id_b64", b64url(twin));
bru.setVar("unknown_twin_b64", b64url("urn:uuid:" + uuid()));
bru.setVar("submodel_id", "urn:uuid:" + uuid());
bru.setVar("part_id", part);
bru.setVar("customer_part_id", "CUST-" + run.toUpperCase());
bru.setVar("lookup_part", b64url(JSON.stringify({ name: "manufacturerPartId", value: part })));
bru.setVar("lookup_part_type", b64url(JSON.stringify({ name: "digitalTwinType", value: "PartType" })));
bru.setVar("lookup_part_instance", b64url(JSON.stringify({ name: "digitalTwinType", value: "PartInstance" })));
bru.setVar("dtr_asset_id", "ic-dtr-" + run);
bru.setVar("pti_asset_id", "ic-pti-" + run);
bru.setVar("access_policy_id", "ic-access-" + run);
bru.setVar("dtr_policy_id", "ic-dtr-usage-" + run);
bru.setVar("pti_policy_id", "ic-pti-usage-" + run);
bru.setVar("dtr_contract_id", "ic-dtr-contract-" + run);
bru.setVar("pti_contract_id", "ic-pti-contract-" + run);
// forget everything from an earlier run
["dtr_offer_id", "dtr_negotiation_id", "dtr_transfer_id", "dtr_endpoint", "dtr_token", "pti_offer_id", "pti_negotiation_id",
 "pti_transfer_id", "pti_endpoint", "pti_token", "submodel_href", "submodel_dsp", "submodel_asset_from_twin",
 "wrong_negotiation_id"].forEach(function (v) { bru.setVar(v, ""); });''',
        tests='test("submodel stored (2xx)", function () { expect(res.getStatus()).to.be.within(200, 299); });',
        docs="""
**Who:** Bob → his submodel server (`POST /<submodel id>`, `localhost:19080`).

**What:** the business data: a **PartTypeInformation 1.0.0** submodel (`urn:samm:io.catenax.part_type_information:1.0.0`)
for one part type. `catenaXId` is the twin's id, `manufacturerPartId` the part number partners search by.

**Script:** creates fresh ids for the whole run (twin, submodel, part number, assets, policies) and the base64url forms
the AAS API needs.
""")
request("01-Provide", 2, "Offer the registry as an asset", "POST", "{{provider_mgmt}}/assets", headers=API_KEY,
        body='''{
  "@context": [ "https://w3id.org/edc/connector/management/v2" ],
  "@type": "Asset",
  "@id": "{{dtr_asset_id}}",
  "properties": {
    "description": "Bob's Digital Twin Registry",
    "http://purl.org/dc/terms/type": { "@id": "https://w3id.org/catenax/taxonomy#DigitalTwinRegistry" },
    "https://w3id.org/catenax/ontology/common#version": "3.0"
  },
  "dataAddress": {
    "@type": "DataAddress",
    "type": "HttpData",
    "baseUrl": "{{dtr_internal}}",
    "proxyPath": "true",
    "proxyQueryParams": "true",
    "proxyMethod": "true",
    "proxyBody": "true"
  }
}''',
        tests='''test("created (200)", function () { expect(res.getStatus()).to.equal(200); });
test("id matches dtr_asset_id", function () { expect(res.getBody()["@id"]).to.equal(bru.getVar("dtr_asset_id")); });''',
        docs="""
**Who:** Bob → his connector (`POST /v4/assets`).

**What:** partners reach the registry **only through the connector**. The asset is typed
`dct:type = cx-taxo:DigitalTwinRegistry`, so a partner can find it in the catalog without knowing its id.
Path, query, method and body of the partner's call are passed on (`proxy*: true`), so the whole AAS API is usable.
""")
request("01-Provide", 3, "Offer the PartTypeInformation submodel as an asset", "POST", "{{provider_mgmt}}/assets",
        headers=API_KEY,
        body=f'''{{
  "@context": [ "https://w3id.org/edc/connector/management/v2" ],
  "@type": "Asset",
  "@id": "{{{{pti_asset_id}}}}",
  "properties": {{
    "description": "PartTypeInformation of {{{{part_id}}}}",
    "http://purl.org/dc/terms/type": {{ "@id": "https://w3id.org/catenax/taxonomy#Submodel" }},
    "https://admin-shell.io/aas/3/0/HasSemantics/semanticId": {{ "@id": "{PTI}" }}
  }},
  "dataAddress": {{
    "@type": "DataAddress",
    "type": "HttpData",
    "baseUrl": "{{{{data_server_internal}}}}/{{{{submodel_id}}}}",
    "proxyPath": "false",
    "proxyQueryParams": "false",
    "proxyMethod": "false",
    "proxyBody": "false"
  }}
}}''',
        tests='''test("created (200)", function () { expect(res.getStatus()).to.equal(200); });
test("id matches pti_asset_id", function () { expect(res.getBody()["@id"]).to.equal(bru.getVar("pti_asset_id")); });''',
        docs="""
**Who:** Bob → his connector (`POST /v4/assets`).

**What:** the submodel asset, typed `cx-taxo:Submodel` with the aspect's **semantic id**. It points at exactly this
submodel (`proxyPath: false`), so the `/submodel` suffix of the Industry Core `href` reaches the same document.
""")
request("01-Provide", 4, "Create the access policy (Alice only)", "POST", "{{provider_mgmt}}/policydefinitions",
        headers=API_KEY,
        body=policy("access_policy_id", "access", [MEMBERSHIP, FRAMEWORK,
                    '{ "leftOperand": "BusinessPartnerNumber", "operator": "isAnyOf", "rightOperand": ["{{consumer_bpn}}"] }']),
        tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
        docs="""
**Who:** Bob → his connector (`POST /v4/policydefinitions`).

**What:** **who may see** the two offers: Catena-X members under the DataExchangeGovernance framework, and only Alice's BPN.
""")
request("01-Provide", 5, "Create the registry usage policy", "POST", "{{provider_mgmt}}/policydefinitions",
        headers=API_KEY, body=policy("dtr_policy_id", "use", [MEMBERSHIP, FRAMEWORK, purpose("cx.core.digitalTwinRegistry:1")]),
        tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
        docs="""
**What:** the contract for **registry access**: usage purpose `cx.core.digitalTwinRegistry:1`.
""")
request("01-Provide", 6, "Create the Industry Core usage policy", "POST", "{{provider_mgmt}}/policydefinitions",
        headers=API_KEY, body=policy("pti_policy_id", "use", [MEMBERSHIP, FRAMEWORK, purpose("cx.core.industrycore:1")]),
        tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
        docs="""
**What:** the contract for the **submodel data**: usage purpose `cx.core.industrycore:1`.
""")
for seq, (cid, aid, pid, what) in enumerate([("dtr_contract_id", "dtr_asset_id", "dtr_policy_id", "registry"),
                                             ("pti_contract_id", "pti_asset_id", "pti_policy_id", "PartTypeInformation")], 7):
    request("01-Provide", seq, f"Publish the {what} offer", "POST", "{{provider_mgmt}}/contractdefinitions",
            headers=API_KEY,
            body=f'''{{
  "@context": [ {MGMT_CTX} ],
  "@type": "ContractDefinition",
  "@id": "{{{{{cid}}}}}",
  "accessPolicyId": "{{{{access_policy_id}}}}",
  "contractPolicyId": "{{{{{pid}}}}}",
  "assetsSelector": [
    {{ "@type": "Criterion", "operandLeft": "https://w3id.org/edc/v0.0.1/ns/id", "operator": "=", "operandRight": "{{{{{aid}}}}}" }}
  ]
}}''',
            tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
            docs=f"""
**Who:** Bob → his connector (`POST /v4/contractdefinitions`).

**What:** asset + access policy + usage policy = the **{what} offer** in Bob's catalog.
""")
request("01-Provide", 9, "Register the digital twin", "POST", "{{dtr_api}}/shell-descriptors",
        headers=[("Edc-Bpn", "{{provider_bpn}}")],
        body=f'''{{
  "id": "{{{{twin_id}}}}",
  "idShort": "sensor-housing-{{{{run_id}}}}",
  "globalAssetId": "{{{{twin_id}}}}",
  "specificAssetIds": [
    {{ "name": "manufacturerId", "value": "{{{{provider_bpn}}}}",
      "externalSubjectId": {{ "type": "ExternalReference", "keys": [ {{ "type": "GlobalReference", "value": "PUBLIC_READABLE" }} ] }} }},
    {{ "name": "manufacturerPartId", "value": "{{{{part_id}}}}",
      "externalSubjectId": {{ "type": "ExternalReference", "keys": [ {{ "type": "GlobalReference", "value": "{{{{consumer_bpn}}}}" }} ] }} }},
    {{ "name": "digitalTwinType", "value": "PartType",
      "externalSubjectId": {{ "type": "ExternalReference", "keys": [ {{ "type": "GlobalReference", "value": "PUBLIC_READABLE" }} ] }} }},
    {{ "name": "customerPartId", "value": "{{{{customer_part_id}}}}",
      "externalSubjectId": {{ "type": "ExternalReference", "keys": [ {{ "type": "GlobalReference", "value": "{{{{other_bpn}}}}" }} ] }} }}
  ],
  "submodelDescriptors": [
    {{
      "id": "{{{{submodel_id}}}}",
      "idShort": "PartTypeInformation",
      "semanticId": {{ "type": "ExternalReference", "keys": [ {{ "type": "GlobalReference", "value": "{PTI}" }} ] }},
      "endpoints": [
        {{
          "interface": "SUBMODEL-3.0",
          "protocolInformation": {{
            "href": "{{{{dataplane_internal}}}}/provider/{{{{submodel_id}}}}/submodel",
            "endpointProtocol": "HTTP",
            "endpointProtocolVersion": [ "1.1" ],
            "subprotocol": "DSP",
            "subprotocolBody": "id={{{{pti_asset_id}}}};dspEndpoint={{{{provider_dsp}}}}",
            "subprotocolBodyEncoding": "plain",
            "securityAttributes": [ {{ "type": "NONE", "key": "NONE", "value": "NONE" }} ]
          }}
        }}
      ]
    }}
  ]
}}''',
        tests='''test("twin registered (201)", function () { expect(res.getStatus()).to.equal(201); });
test("id is the Catena-X id", function () { expect(res.getBody().id).to.equal(bru.getVar("twin_id")); });
test("one submodel: PartTypeInformation", function () { expect(res.getBody().submodelDescriptors[0].idShort).to.equal("PartTypeInformation"); });''',
        docs=f"""
**Who:** Bob → his Digital Twin Registry, directly (`POST /api/v3/shell-descriptors`).

**What:** the **digital twin** of the part type (CX-0126 Industry Core: Part Type):
- `globalAssetId` = `catenaXId` of the submodel
- `specificAssetIds`: `manufacturerId` (public), `manufacturerPartId` (**Alice** only), `digitalTwinType=PartType` (public),
  and a `customerPartId` for **another customer** (`other_bpn`). The registry hands each id only to the partner named
  in its `externalSubjectId`.
- one **submodel descriptor** with the semantic id `{PTI}`. Its endpoint says where the data is: `href` on Bob's data plane,
  and `subprotocolBody` = which asset to negotiate (`id=…`) at which connector (`dspEndpoint=…`).
""")

# ---------------------------------------------------------------------------------------------------------------- 02
folder("02-Consume", 3, """
# 02 · Consume: Alice finds the twin and reads its data

**Actor: consumer Alice** (`BPNL000000000002`). She knows Bob's connector and the part number, nothing else.

```
01 catalog: which asset is Bob's registry?        (dct:type = DigitalTwinRegistry)
02–04 contract + EDR for the registry             (cx.core.digitalTwinRegistry:1)
05 lookup by manufacturerPartId ── through Bob's data plane ──> twin id
06 read the twin ─────────────────────────────────────────────> submodel PartTypeInformation:
                                                                  href + asset id + Bob's DSP endpoint
07 catalog: the PartTypeInformation offer          (asset id from the twin)
08–10 contract + EDR for the submodel              (cx.core.industrycore:1)
11 GET href with the token ───────────────────────────────────> the PartTypeInformation
```

Everything Alice reads from Bob goes **through his data plane** with a token from a contract. The registry sees
Alice's BPN (`Edc-Bpn`, set by the data plane) and shows her only the ids meant for her.
""")
request("02-Consume", 1, "Find Bob's registry in his catalog", "POST", "{{consumer_mgmt}}/catalog/request",
        headers=API_KEY,
        body=catalog_body('{ "@type": "Criterion", "operandLeft": "\'http://purl.org/dc/terms/type\'.\'@id\'", "operator": "=", "operandRight": "https://w3id.org/catenax/taxonomy#DigitalTwinRegistry" }'),
        tests='''const ds = [].concat(res.getBody().dataset || []);
const mine = ds.filter(function (d) { return (d["@id"] || d.id) === bru.getVar("dtr_asset_id"); });
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("every dataset found is a registry", function () {
  ds.forEach(function (d) { expect(JSON.stringify(d)).to.contain("DigitalTwinRegistry"); });
});
test("this run's registry offer is there", function () { expect(mine.length).to.equal(1); });
test("offer carries the registry usage purpose", function () { expect(JSON.stringify(mine[0].hasPolicy)).to.contain("cx.core.digitalTwinRegistry:1"); });
bru.setVar("dtr_offer_id", [].concat(mine[0].hasPolicy)[0]["@id"]);''',
        docs="""
**Who:** Alice → her connector (`POST /v4/catalog/request`) → Bob's connector over DSP.

**What:** Alice filters Bob's catalog by **type**, not by id: `'http://purl.org/dc/terms/type'.'@id' = cx-taxo:DigitalTwinRegistry`.
That is how Industry Core consumers discover a partner's registry.

**Look at:** the offer id is saved as `dtr_offer_id`.
""")
request("02-Consume", 2, "Sign the registry contract (EDR)", "POST", "{{consumer_mgmt}}/edrs", headers=API_KEY,
        body=edr_request("dtr_offer_id", "dtr_asset_id", "cx.core.digitalTwinRegistry:1"),
        before=need("dtr_offer_id", "No registry offer yet: send 02-Consume/01 first."),
        tests='''test("negotiation started (200)", function () { expect(res.getStatus()).to.equal(200); });
bru.setVar("dtr_negotiation_id", res.getBody()["@id"]);
bru.setVar("dtr_transfer_id", "");''',
        docs="""
**Who:** Alice → her connector (`POST /v4/edrs`) → Bob's connector.

**What:** contract negotiation plus transfer in one go (Tractus-X "EDR negotiation"). Bob's connector checks Alice's
credentials against `cx.core.digitalTwinRegistry:1`.
""")
request("02-Consume", 3, "Wait for the registry EDR", "POST", "{{consumer_mgmt}}/edrs/request", headers=API_KEY,
        body=edr_query("dtr"), before=need("dtr_negotiation_id", "No negotiation yet: send 02-Consume/02 first.") + '\nbru.setVar("dtr_transfer_id", "");',
        after=wait_edr("dtr"),
        tests='''test("EDR ready (after " + bru.getVar("dtr_poll_attempt") + " request(s))", function () { expect(bru.getVar("dtr_edr_ready")).to.equal("yes"); });
test("contract agreed", function () { expect(bru.getVar("dtr_agreement_id")).to.be.a("string").and.not.empty; });''',
        docs="""
**What:** waits until the registry contract is agreed and the transfer produced an **EDR**. A single Send is enough:
the script asks again by itself.
""")
request("02-Consume", 4, "Get the registry address and token", "GET",
        "{{consumer_mgmt}}/edrs/{{dtr_transfer_id}}/dataaddress?auto_refresh=true", headers=API_KEY,
        before=find_edr("dtr", "dtr_asset_id", "02-Consume/02 and 03"),
        tests='''const b = res.getBody() || {};
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("endpoint is Bob's data plane", function () { expect(b.endpoint).to.contain(bru.getEnvVar("dataplane_internal")); });
test("token present", function () { expect(b.authorization).to.be.a("string").and.not.empty; });
if (b.endpoint && b.authorization) {
  bru.setVar("dtr_endpoint", b.endpoint.replace(bru.getEnvVar("dataplane_internal"), bru.getEnvVar("dataplane_public")));
  bru.setVar("dtr_token", b.authorization);
}''',
        docs="""
**Who:** Alice → her connector (`GET /v4/edrs/{transfer}/dataaddress`).

**What:** the registry's address on Bob's data plane and the access token. The address is the one inside the stack
(`tx-data-proxy:8080`); the script rewrites it to the port published on this machine.
""")
request("02-Consume", 5, "Look up the twin by part number", "GET",
        "{{dtr_endpoint}}/lookup/shells?assetIds={{lookup_part}}", headers=[("Authorization", "{{dtr_token}}")],
        before=need("dtr_token", "No registry token yet: send 02-Consume/04 first."),
        tests='''test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("exactly the twin of the part number", function () { expect(res.getBody().result).to.eql([bru.getVar("twin_id")]); });''',
        docs="""
**Who:** Alice → **Bob's data plane** → Bob's registry (`GET /lookup/shells?assetIds=<base64url {name, value}>`).

**What:** Alice knows the part number (`manufacturerPartId`) and asks for the twin id. The registry finds it because Bob
shared that id with Alice's BPN.
""")
request("02-Consume", 6, "Read the digital twin", "GET", "{{dtr_endpoint}}/shell-descriptors/{{twin_id_b64}}",
        headers=[("Authorization", "{{dtr_token}}")],
        before=need("dtr_token", "No registry token yet: send 02-Consume/04 first."),
        tests=f'''const twin = res.getBody() || {{}};
const ids = {{}};
(twin.specificAssetIds || []).forEach(function (s) {{ ids[s.name] = s.value; }});
const sm = (twin.submodelDescriptors || []).filter(function (d) {{ return JSON.stringify(d.semanticId).indexOf("{PTI}") >= 0; }});
test("status 200", function () {{ expect(res.getStatus()).to.equal(200); }});
test("globalAssetId is the Catena-X id", function () {{ expect(twin.globalAssetId).to.equal(bru.getVar("twin_id")); }});
test("digitalTwinType is PartType", function () {{ expect(ids.digitalTwinType).to.equal("PartType"); }});
test("manufacturerPartId is visible to Alice", function () {{ expect(ids.manufacturerPartId).to.equal(bru.getVar("part_id")); }});
test("one PartTypeInformation submodel", function () {{ expect(sm.length).to.equal(1); }});
const pi = sm[0].endpoints[0].protocolInformation;
const body = {{}};
pi.subprotocolBody.split(";").forEach(function (kv) {{ const i = kv.indexOf("="); body[kv.slice(0, i)] = kv.slice(i + 1); }});
test("endpoint is SUBMODEL-3.0 over DSP", function () {{
  expect(sm[0].endpoints[0].interface).to.equal("SUBMODEL-3.0");
  expect(pi.subprotocol).to.equal("DSP");
}});
test("subprotocolBody names the asset and Bob's DSP endpoint", function () {{
  expect(body.id).to.equal(bru.getVar("pti_asset_id"));
  expect(body.dspEndpoint).to.equal(bru.getEnvVar("provider_dsp"));
}});
bru.setVar("submodel_href", pi.href);
bru.setVar("submodel_asset_from_twin", body.id);
bru.setVar("submodel_dsp", body.dspEndpoint);''',
        docs="""
**Who:** Alice → Bob's data plane → Bob's registry (`GET /shell-descriptors/<base64url twin id>`).

**What:** the twin as **Alice** sees it. Its PartTypeInformation submodel descriptor tells her the rest of the way:
`subprotocolBody` = which asset at which connector, `href` = where to fetch it once she holds a contract.
""")
request("02-Consume", 7, "Find the PartTypeInformation offer", "POST", "{{consumer_mgmt}}/catalog/request",
        headers=API_KEY,
        body=catalog_body('{ "@type": "Criterion", "operandLeft": "https://w3id.org/edc/v0.0.1/ns/id", "operator": "=", "operandRight": "{{submodel_asset_from_twin}}" }',
                          dsp="{{submodel_dsp}}"),
        before=need("submodel_asset_from_twin", "No twin read yet: send 02-Consume/06 first."),
        tests='''const ds = [].concat(res.getBody().dataset || []);
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("exactly one dataset: the asset named in the twin", function () {
  expect(ds.length).to.equal(1);
  expect(ds[0]["@id"] || ds[0].id).to.equal(bru.getVar("submodel_asset_from_twin"));
});
test("offer carries the Industry Core usage purpose", function () { expect(JSON.stringify(ds[0].hasPolicy)).to.contain("cx.core.industrycore:1"); });
bru.setVar("pti_offer_id", [].concat(ds[0].hasPolicy)[0]["@id"]);''',
        docs="""
**Who:** Alice → her connector → the connector named in the twin (`dspEndpoint`).

**What:** the asset id and the connector come **from the twin**, not from Alice's own knowledge.
""")
request("02-Consume", 8, "Sign the Industry Core contract (EDR)", "POST", "{{consumer_mgmt}}/edrs", headers=API_KEY,
        body=edr_request("pti_offer_id", "submodel_asset_from_twin", "cx.core.industrycore:1", dsp="{{submodel_dsp}}"),
        before=need("pti_offer_id", "No PartTypeInformation offer yet: send 02-Consume/07 first."),
        tests='''test("negotiation started (200)", function () { expect(res.getStatus()).to.equal(200); });
bru.setVar("pti_negotiation_id", res.getBody()["@id"]);
bru.setVar("pti_transfer_id", "");''',
        docs="""
**What:** the contract for the submodel data, under usage purpose `cx.core.industrycore:1`.
""")
request("02-Consume", 9, "Wait for the Industry Core EDR", "POST", "{{consumer_mgmt}}/edrs/request", headers=API_KEY,
        body=edr_query("pti"), before=need("pti_negotiation_id", "No negotiation yet: send 02-Consume/08 first.") + '\nbru.setVar("pti_transfer_id", "");',
        after=wait_edr("pti"),
        tests='''test("EDR ready (after " + bru.getVar("pti_poll_attempt") + " request(s))", function () { expect(bru.getVar("pti_edr_ready")).to.equal("yes"); });
test("contract agreed", function () { expect(bru.getVar("pti_agreement_id")).to.be.a("string").and.not.empty; });''',
        docs="""
**What:** waits for the agreement and the EDR of the submodel transfer.
""")
request("02-Consume", 10, "Get the submodel token", "GET",
        "{{consumer_mgmt}}/edrs/{{pti_transfer_id}}/dataaddress?auto_refresh=true", headers=API_KEY,
        before=find_edr("pti", "pti_asset_id", "02-Consume/08 and 09"),
        tests='''const b = res.getBody() || {};
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("token present", function () { expect(b.authorization).to.be.a("string").and.not.empty; });
test("the twin's href is on the data plane of this EDR", function () { expect(bru.getVar("submodel_href").indexOf(b.endpoint)).to.equal(0); });
if (b.authorization) { bru.setVar("pti_token", b.authorization); }''',
        docs="""
**What:** the access token for the submodel. The test checks that the `href` from the twin lies on the data plane
the EDR names, so the token fits the address.
""")
request("02-Consume", 11, "Fetch the PartTypeInformation", "GET", "{{submodel_href_public}}",
        headers=[("Authorization", "{{pti_token}}")],
        before=need("pti_token", "No submodel token yet: send 02-Consume/10 first.") + '''
bru.setVar("submodel_href_public", bru.getVar("submodel_href").replace(bru.getEnvVar("dataplane_internal"), bru.getEnvVar("dataplane_public")));''',
        tests='''const b = res.getBody() || {};
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("catenaXId is the twin", function () { expect(b.catenaXId).to.equal(bru.getVar("twin_id")); });
test("manufacturerPartId is the part number", function () { expect(b.partTypeInformation.manufacturerPartId).to.equal(bru.getVar("part_id")); });
test("PartTypeInformation 1.0.0 shape", function () {
  expect(b.partTypeInformation.nameAtManufacturer).to.be.a("string").and.not.empty;
  expect(b.partTypeInformation.partClassification).to.be.an("array").that.is.not.empty;
  expect(b.partSitesInformationAsPlanned).to.be.an("array");
});''',
        docs="""
**Who:** Alice → **Bob's data plane** (`GET <href>` with the token) → Bob's submodel server.

**What:** the data arrives. Its `catenaXId` closes the loop: it is the twin Alice found by part number.
""")

# ---------------------------------------------------------------------------------------------------------------- 03
folder("03-Refusals", 4, """
# 03 · Refusals: what must **not** work

Run after 02-Consume (the refusals reuse its registry token).

| Request | Expected |
|---|---|
| registry call without a token | 401 |
| registry call with a forged token | 401 |
| unknown twin | 404 |
| lookup for a PartInstance twin with the PartType's part number | no twin |
| the id Bob shared with another customer | hidden from Alice |
| a partner Bob did not share the twin with | finds nothing |
| contract with a usage purpose Bob did not offer | negotiation TERMINATED |
| an asset Bob never published | not in the catalog |
""")
request("03-Refusals", 1, "No token, no registry", "GET", "{{dataplane_public}}/provider/lookup/shells?assetIds={{lookup_part}}",
        tests='test("401 without a token", function () { expect(res.getStatus()).to.equal(401); });',
        docs="""
**What:** Bob's data plane answers nobody without an access token from a contract.
""")
request("03-Refusals", 2, "A forged token is refused", "GET", "{{dataplane_public}}/provider/lookup/shells?assetIds={{lookup_part}}",
        headers=[("Authorization", "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0.eyJkYXRhc2V0SWQiOiJpYy1kdHIiLCJzdWIiOiJtYWxsb3J5In0.")],
        tests='test("401 for an unsigned token", function () { expect(res.getStatus()).to.equal(401); });',
        docs="""
**What:** a token Bob's data plane did not sign (`alg: none`, made-up claims) is refused: siglet checks signature,
expiry and that it issued the token itself.
""")
request("03-Refusals", 3, "An unknown twin is not found", "GET", "{{dtr_endpoint}}/shell-descriptors/{{unknown_twin_b64}}",
        headers=[("Authorization", "{{dtr_token}}")],
        before=need("dtr_token", "No registry token yet: run 02-Consume first."),
        tests='test("404", function () { expect(res.getStatus()).to.equal(404); });',
        docs="""
**What:** with a valid registry contract, asking for a twin that does not exist answers 404.
""")
request("03-Refusals", 4, "The part type is no part instance", "GET",
        "{{dtr_endpoint}}/lookup/shells?assetIds={{lookup_part}}&assetIds={{lookup_part_instance}}",
        headers=[("Authorization", "{{dtr_token}}")],
        before=need("dtr_token", "No registry token yet: run 02-Consume first."),
        tests='''test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("no twin: the part number belongs to a PartType twin", function () { expect(res.getBody().result).to.eql([]); });''',
        docs="""
**What:** every asset id of a lookup must match. The part number with `digitalTwinType=PartInstance` finds nothing,
because the twin is a **PartType** (CX-0126 keeps part types and part instances apart).
""")
request("03-Refusals", 5, "The id for another customer stays hidden", "GET",
        "{{dtr_endpoint}}/shell-descriptors/{{twin_id_b64}}", headers=[("Authorization", "{{dtr_token}}")],
        before=need("dtr_token", "No registry token yet: run 02-Consume first."),
        after='''const r = await bru.sendRequest({
  method: "GET",
  url: bru.getEnvVar("dtr_api") + "/shell-descriptors/" + bru.getVar("twin_id_b64"),
  headers: { "Edc-Bpn": bru.getEnvVar("provider_bpn") }
});
bru.setVar("owner_view", JSON.stringify(r && r.data));''',
        tests='''const names = (res.getBody().specificAssetIds || []).map(function (s) { return s.name; });
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("Alice does not see customerPartId", function () { expect(names).to.not.include("customerPartId"); });
test("Alice does not see the other customer's value", function () { expect(JSON.stringify(res.getBody())).to.not.contain(bru.getVar("customer_part_id")); });
test("the twin does hold it (Bob's own view)", function () { expect(bru.getVar("owner_view")).to.contain(bru.getVar("customer_part_id")); });''',
        docs="""
**What:** the twin carries a `customerPartId` that Bob shared with **another customer** (`other_bpn`). Read through the data
plane, as Alice, it is missing; Bob's own view (direct, as owner) shows it. The registry filters by the `Edc-Bpn` the data
plane sets from Alice's identity.
""")
request("03-Refusals", 6, "A partner the twin is not shared with finds nothing", "GET",
        "{{dtr_api}}/lookup/shells?assetIds={{lookup_part}}", headers=[("Edc-Bpn", "{{unknown_bpn}}")],
        tests='''test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("no twin for that partner", function () { expect(res.getBody().result).to.eql([]); });''',
        docs="""
**Who:** directly at Bob's registry, with the `Edc-Bpn` header Bob's data plane would set for a partner `unknown_bpn`.

**What:** the part number was shared with Alice only, so for any other partner the lookup is empty. (No second consumer
connector runs in this stack, so this request plays the data plane's part.)
""")
request("03-Refusals", 7, "A usage purpose Bob did not offer is refused", "POST", "{{consumer_mgmt}}/edrs", headers=API_KEY,
        body=edr_request("pti_offer_id", "pti_asset_id", "cx.core.qualityNotification:1"),
        before=need("pti_offer_id", "No PartTypeInformation offer yet: run 02-Consume first."),
        after='''// The negotiation starts (200) and fails at Bob's connector: wait for its final state.
const id = res.getBody()["@id"];
bru.setVar("wrong_negotiation_id", id);
let state = "";
for (let i = 0; i < 20 && ["TERMINATED", "FINALIZED"].indexOf(state) < 0; i++) {
  await bru.sleep(1000);
  const r = await bru.sendRequest({
    method: "GET",
    url: bru.getEnvVar("consumer_mgmt") + "/contractnegotiations/" + id + "/state",
    headers: { "X-Api-Key": bru.getEnvVar("connector_api_key") }
  });
  state = (r && r.data && r.data.state) || "";
}
bru.setVar("wrong_negotiation_state", state);''',
        tests='''test("negotiation accepted for processing (200)", function () { expect(res.getStatus()).to.equal(200); });
test("negotiation TERMINATED, no agreement", function () { expect(bru.getVar("wrong_negotiation_state")).to.equal("TERMINATED"); });''',
        docs="""
**What:** Alice asks for the PartTypeInformation offer but under `cx.core.qualityNotification:1`. The policy in a contract
request must be the offered one, so Bob's connector terminates the negotiation.
""")
request("03-Refusals", 8, "An asset Bob never published is not in the catalog", "POST", "{{consumer_mgmt}}/catalog/request",
        headers=API_KEY,
        body=catalog_body('{ "@type": "Criterion", "operandLeft": "https://w3id.org/edc/v0.0.1/ns/id", "operator": "=", "operandRight": "ic-never-published-{{run_id}}" }'),
        tests='''test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("no dataset", function () { expect([].concat(res.getBody().dataset || [])).to.have.length(0); });''',
        docs="""
**What:** an asset without a contract definition is not offered: the catalog stays empty.
""")

# ---------------------------------------------------------------------------------------------------------------- 04
folder("04-Cleanup", 5, """
# 04 · Cleanup: Bob withdraws the twin and the offers

Assets referenced by an agreement stay (409): contracts keep their history.
""")
request("04-Cleanup", 1, "Delete the digital twin", "DELETE", "{{dtr_api}}/shell-descriptors/{{twin_id_b64}}",
        headers=[("Edc-Bpn", "{{provider_bpn}}")],
        tests='test("deleted (204)", function () { expect(res.getStatus()).to.equal(204); });',
        docs="**What:** removes the twin from Bob's registry.")
cleanup = [("contractdefinitions", "dtr_contract_id", "registry contract definition"),
           ("contractdefinitions", "pti_contract_id", "PartTypeInformation contract definition"),
           ("policydefinitions", "dtr_policy_id", "registry usage policy"),
           ("policydefinitions", "pti_policy_id", "Industry Core usage policy"),
           ("policydefinitions", "access_policy_id", "access policy")]
for seq, (kind, var, what) in enumerate(cleanup, 2):
    request("04-Cleanup", seq, f"Delete the {what}", "DELETE", "{{provider_mgmt}}/" + kind + "/{{" + var + "}}",
            headers=API_KEY, tests='test("deleted (204)", function () { expect(res.getStatus()).to.equal(204); });',
            docs=f"**What:** withdraws the {what}.")
for seq, (var, what) in enumerate([("dtr_asset_id", "registry asset"), ("pti_asset_id", "PartTypeInformation asset")], 7):
    request("04-Cleanup", seq, f"Try to delete the {what}", "DELETE", "{{provider_mgmt}}/assets/{{" + var + "}}",
            headers=API_KEY,
            tests='test("kept (409): an agreement references it", function () { expect(res.getStatus()).to.equal(409); });',
            docs=f"**What:** the {what} is referenced by Alice's agreement, so Bob's connector keeps it (409).")

# ---------------------------------------------------------------------------------------------------------------- env
env = [("provider_mgmt", "http://127.0.0.1:19181/management/v4"), ("provider_dsp", "http://provider:8082/api/v1/dsp/2025-1"),
       ("provider_did", "did:web:identityhub%3A7083:provider"), ("provider_bpn", "BPNL000000000001"),
       ("consumer_mgmt", "http://127.0.0.1:29181/management/v4"), ("consumer_did", "did:web:identityhub%3A7083:consumer"),
       ("consumer_bpn", "BPNL000000000002"), ("other_bpn", "BPNL000000000099"), ("unknown_bpn", "BPNL00000000NONE"),
       ("connector_api_key", "password"), ("dtr_api", "http://127.0.0.1:14243/api/v3"), ("dtr_internal", "http://dtr:4243/api/v3"),
       ("data_server", "http://127.0.0.1:19080"), ("data_server_internal", "http://submodelserver:8080"),
       ("dataplane_internal", "http://tx-data-proxy:8080"), ("dataplane_public", "http://127.0.0.1:19190")]
with open(os.path.join(OUT, "environments", "edc10-local.yml"), "w") as f:
    f.write("variables:\n" + "".join(f"  - name: {k}\n    value: {v}\n" for k, v in env))
