"""Generates this Bruno (OpenCollection YAML) collection: python3 tools/generate.py . (overwrites the request files)."""
import glob
import os
import re
import sys
import textwrap

OUT = sys.argv[1]

# Write in place and only what changed: the Bruno app watches these files, and deleting and recreating a folder
# within milliseconds makes it lose requests. Stale files are removed at the end (sweep()).
WRITTEN = set()


class out:
    def __init__(self, path):
        self.path, self.parts = path, []

    def __enter__(self):
        return self

    def write(self, text):
        self.parts.append(text)

    def __exit__(self, *exc):
        text = "".join(self.parts)
        WRITTEN.add(os.path.abspath(self.path))
        try:
            with open(self.path) as f:
                if f.read() == text:
                    return
        except FileNotFoundError:
            pass
        with open(self.path, "w") as f:
            f.write(text)


def sweep():
    """Removes request files (and numbered folders) this run did not write."""
    for path in glob.glob(os.path.join(OUT, "[0-9][0-9]-*", "*.yml")):
        if os.path.abspath(path) not in WRITTEN:
            os.remove(path)
    for d in glob.glob(os.path.join(OUT, "[0-9][0-9]-*")):
        if os.path.isdir(d) and not os.listdir(d):
            os.rmdir(d)
MGMT_CTX = '"https://w3id.org/edc/connector/management/v2"'
POLICY_CTX = '''[
      "https://w3id.org/catenax/2025/9/policy/odrl.jsonld",
      "https://w3id.org/catenax/2025/9/policy/context.jsonld",
      "https://w3id.org/edc/connector/management/v2"
    ]'''
API_KEY = [("X-Api-Key", "{{connector_api_key}}")]
PTI = "urn:samm:io.catenax.part_type_information:1.0.0#PartTypeInformation"
BOM = "urn:samm:io.catenax.single_level_bom_as_planned:3.0.0#SingleLevelBomAsPlanned"
USAGE = "urn:samm:io.catenax.single_level_usage_as_planned:2.0.0#SingleLevelUsageAsPlanned"
SERIAL = "urn:samm:io.catenax.serial_part:3.0.0#SerialPart"
BOM_BUILT = "urn:samm:io.catenax.single_level_bom_as_built:3.0.0#SingleLevelBomAsBuilt"
USAGE_BUILT = "urn:samm:io.catenax.single_level_usage_as_built:3.0.0#SingleLevelUsageAsBuilt"
# the aspects of 05 and 06: variable prefix -> (idShort, semantic id)
ASPECTS = {"bom": ("SingleLevelBomAsPlanned", BOM), "usage": ("SingleLevelUsageAsPlanned", USAGE),
           "serial": ("SerialPart", SERIAL), "bom_built": ("SingleLevelBomAsBuilt", BOM_BUILT),
           "screw_serial": ("SerialPart", SERIAL), "usage_built": ("SingleLevelUsageAsBuilt", USAGE_BUILT)}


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


# Tags for the Runner's and bru run's include / exclude filters (README: "Tags").
FOLDER_TAGS = {
    "00-Preflight": ["smoke", "journey"],
    "01-Provide": ["journey", "cx-0126"],
    "02-Consume": ["journey", "cx-0126"],
    "03-Refusals": ["journey", "cx-0126"],
    "04-Partner": ["journey", "cx-0126"],
    "05-BOM-as-planned": ["journey", "cx-0126"],
    "06-Serialized-parts": ["journey", "cx-0127"],
    "07-Cleanup": ["journey", "cleanup"],
    "08-Negotiation-step-by-step": ["standalone"],
    "09-Registry-API": ["standalone"],
    "10-Unique-ID-Push": ["standalone", "unique-id-push"],
}
# requests that check a refusal or what must stay hidden; every folder of 03 is negative
NEGATIVE = {("04-Partner", 5), ("04-Partner", 6), ("04-Partner", 7),
            ("08-Negotiation-step-by-step", 23), ("09-Registry-API", 12), ("09-Registry-API", 13),
            ("10-Unique-ID-Push", 11), ("10-Unique-ID-Push", 12), ("10-Unique-ID-Push", 13), ("10-Unique-ID-Push", 14),
            ("10-Unique-ID-Push", 15), ("10-Unique-ID-Push", 16), ("10-Unique-ID-Push", 17), ("10-Unique-ID-Push", 24)}


def tags_for(folder, seq, url):
    tags = list(FOLDER_TAGS.get(folder, []))
    tags.append("negative" if folder == "03-Refusals" or (folder, seq) in NEGATIVE else "positive")
    if "_mgmt}}" in url:
        tags.append("edc")
    if "{{dtr_api}}" in url or "dtr_endpoint}}" in url or "/shell-descriptors" in url or "/lookup/" in url:
        tags.append("dtr")
    if "dataplane_public" in url or url.startswith(("{{dtr_endpoint", "{{partner_dtr_endpoint")) or "_href" in url or url.startswith(("{{neg_endpoint", "{{pti_endpoint")):
        tags.append("dataplane")
    if url.startswith("{{data_server}}"):
        tags.append("submodel-server")
    if url.startswith("{{uip_"):
        tags.append("dataplane")
    if url.startswith("{{uniqueid_inbox}}"):
        tags.append("inbox")
    return list(dict.fromkeys(tags))


def request(folder, seq, name, method, url, *, headers=(), body=None, before=None, after=None, tests=None, docs=""):
    # The connector API key comes from the collection (Auth: API Key, inherited); a request that sets it itself
    # inherits instead. Every other request (registry, data plane, submodel server) has no auth.
    auth = "inherit" if tuple(API_KEY[0]) in [tuple(h) for h in headers] else None
    headers = [h for h in headers if tuple(h) != tuple(API_KEY[0])]
    tags = tags_for(folder, seq, url)
    lines = ["info:", f"  name: {seq:02d}-{name}", "  type: http", f"  seq: {seq}", "  tags:"]
    lines += [f"    - {tag}" for tag in tags]
    lines += ["", "http:", f"  method: {method}", f'  url: "{url}"']
    if headers:
        lines.append("  headers:")
        for k, v in headers:
            lines += [f"    - name: {k}", f'      value: "{v}"']
    if auth:
        lines.append(f"  auth: {auth}")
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
    with out(path) as f:
        f.write("\n".join(lines))


def folder(name, seq, docs):
    os.makedirs(os.path.join(OUT, name), exist_ok=True)
    with out(os.path.join(OUT, name, "folder.yml")) as f:
        f.write("\n".join(["info:", f"  name: {name}", "  type: folder", f"  seq: {seq}", "", "request:", "  auth: inherit", "", "docs:",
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


def edr_request(offer_var, asset_var, purpose_id, dsp="{{provider_dsp}}", assigner="{{provider_did}}"):
    return f'''{{
  "@context": {POLICY_CTX},
  "@type": "ContractRequest",
  "counterPartyAddress": "{dsp}",
  "protocol": "dataspace-protocol-http:2025-1",
  "policy": {{
    "@id": "{{{{{offer_var}}}}}",
    "@type": "Offer",
    "assigner": "{assigner}",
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


def wait_edr(prefix, mgmt="consumer_mgmt"):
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
    url: bru.getEnvVar("{mgmt}") + "/edrs/request",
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


def find_edr(prefix, asset_var, steps, mgmt="consumer_mgmt"):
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
      url: bru.getEnvVar("{mgmt}") + "/edrs/request",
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


def catalog_body(criteria, dsp="{{provider_dsp}}", counterparty="{{provider_did}}"):
    return f'''{{
  "@context": [ {MGMT_CTX} ],
  "@type": "CatalogRequest",
  "counterPartyAddress": "{dsp}",
  "counterPartyId": "{counterparty}",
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
request("00-Preflight", 2, "All three connectors have a pull data plane", "GET", "{{provider_mgmt}}/dataplanes",
        headers=API_KEY,
        after='''const r = await bru.sendRequest({
  method: "GET",
  url: bru.getEnvVar("consumer_mgmt") + "/dataplanes",
  headers: { "X-Api-Key": bru.getEnvVar("connector_api_key") }
});
bru.setVar("consumer_dataplanes", JSON.stringify(r && r.data));
const p = await bru.sendRequest({
  method: "GET",
  url: bru.getEnvVar("partner_mgmt") + "/dataplanes",
  headers: { "X-Api-Key": bru.getEnvVar("connector_api_key") }
});
bru.setVar("partner_dataplanes", JSON.stringify(p && p.data));''',
        tests='''test("provider: status 200", function () { expect(res.getStatus()).to.equal(200); });
test("provider: a data plane for HttpData-PULL", function () { expect(JSON.stringify(res.getBody())).to.contain("HttpData-PULL"); });
test("consumer: a data plane for HttpData-PULL", function () { expect(bru.getVar("consumer_dataplanes")).to.contain("HttpData-PULL"); });
test("partner: a data plane for HttpData-PULL", function () { expect(bru.getVar("partner_dataplanes")).to.contain("HttpData-PULL"); });''',
        docs="""
**Who:** Bob, Alice and Charlie → their connectors (`GET /v4/dataplanes`).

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
asset ic-pti-<run>  ── usage: cx.core.industrycore:1 ──────── access: Alice's BPN only
asset ic-dtr-<run>  ── usage: cx.core.digitalTwinRegistry:1 ── access: Alice's and Charlie's BPN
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
// 04-06: Charlie's registry access, a child part type, a serialized part and a serialized screw
bru.setVar("dtr_access_policy_id", "ic-dtr-access-" + run);
const child = "urn:uuid:" + uuid(), instance = "urn:uuid:" + uuid(), screw = "urn:uuid:" + uuid();
const serial = "SN-" + run.toUpperCase() + "-1";
bru.setVar("child_twin_id", child);
bru.setVar("child_twin_id_b64", b64url(child));
bru.setVar("child_part_id", "IC-SCREW-" + run.toUpperCase());
bru.setVar("instance_twin_id", instance);
bru.setVar("instance_twin_id_b64", b64url(instance));
bru.setVar("serial_number", serial);
bru.setVar("screw_twin_id", screw);
bru.setVar("screw_twin_id_b64", b64url(screw));
bru.setVar("screw_serial_number", "SN-SCREW-" + run.toUpperCase() + "-1");
bru.setVar("lookup_serial", b64url(JSON.stringify({ name: "partInstanceId", value: serial })));
["bom", "usage", "serial", "bom_built", "screw_serial", "usage_built"].forEach(function (k) {
  const slug = k.replace("_", "-");
  bru.setVar(k + "_submodel_id", "urn:uuid:" + uuid());
  bru.setVar(k + "_asset_id", "ic-" + slug + "-" + run);
  bru.setVar(k + "_contract_id", "ic-" + slug + "-contract-" + run);
  ["offered", "href", "dsp", "asset_from_twin", "token", "href_public"].forEach(function (v) { bru.setVar(k + "_" + v, ""); });
});
// forget everything from an earlier run
["dtr_offer_id", "dtr_negotiation_id", "dtr_transfer_id", "dtr_endpoint", "dtr_token", "pti_offer_id", "pti_negotiation_id",
 "pti_transfer_id", "pti_endpoint", "pti_token", "submodel_href", "submodel_dsp", "submodel_asset_from_twin",
 "wrong_negotiation_id", "partner_dtr_offer_id", "partner_negotiation_id", "partner_transfer_id", "partner_dtr_endpoint",
 "partner_dtr_token", "child_from_bom_b64", "screw_from_bom_b64"].forEach(function (v) { bru.setVar(v, ""); });''',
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

**What:** **who may see** the PartTypeInformation offer (and the aspects of 05 and 06): Catena-X members under the
DataExchangeGovernance framework, and only Alice's BPN.
""")
request("01-Provide", 5, "Create the registry access policy (Alice and Charlie)", "POST", "{{provider_mgmt}}/policydefinitions",
        headers=API_KEY,
        body=policy("dtr_access_policy_id", "access", [MEMBERSHIP, FRAMEWORK,
                    '{ "leftOperand": "BusinessPartnerNumber", "operator": "isAnyOf", "rightOperand": ["{{consumer_bpn}}", "{{partner_bpn}}"] }']),
        tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
        docs="""
**What:** the registry is open to **both** partners, Alice and Charlie (`BPNL000000000003`). Which twin ids each one
sees is the registry's decision (04-Partner).

**Look at:** a list of two BPNs. EDC 1.0 hands such a right operand to the policy function as a `List`, a single value
as a `String`; the Tractus-X BPN function in this stack's fork handles both.
""")
request("01-Provide", 6, "Create the registry usage policy", "POST", "{{provider_mgmt}}/policydefinitions",
        headers=API_KEY, body=policy("dtr_policy_id", "use", [MEMBERSHIP, FRAMEWORK, purpose("cx.core.digitalTwinRegistry:1")]),
        tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
        docs="""
**What:** the contract for **registry access**: usage purpose `cx.core.digitalTwinRegistry:1`.
""")
request("01-Provide", 7, "Create the Industry Core usage policy", "POST", "{{provider_mgmt}}/policydefinitions",
        headers=API_KEY, body=policy("pti_policy_id", "use", [MEMBERSHIP, FRAMEWORK, purpose("cx.core.industrycore:1")]),
        tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
        docs="""
**What:** the contract for the **submodel data**: usage purpose `cx.core.industrycore:1`.
""")
for seq, (cid, aid, pid, acc, what) in enumerate([("dtr_contract_id", "dtr_asset_id", "dtr_policy_id", "dtr_access_policy_id", "registry"),
                                                  ("pti_contract_id", "pti_asset_id", "pti_policy_id", "access_policy_id", "PartTypeInformation")], 8):
    request("01-Provide", seq, f"Publish the {what} offer", "POST", "{{provider_mgmt}}/contractdefinitions",
            headers=API_KEY,
            body=f'''{{
  "@context": [ {MGMT_CTX} ],
  "@type": "ContractDefinition",
  "@id": "{{{{{cid}}}}}",
  "accessPolicyId": "{{{{{acc}}}}}",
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
request("01-Provide", 10, "Register the digital twin", "POST", "{{dtr_api}}/shell-descriptors",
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

**What:** the part number was shared with Alice only, so for any other partner the lookup is empty. This request
plays the data plane's part for a BPN without a connector; 04-Partner shows the same with Charlie's real connector.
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

# ---------------------------------------------------------------------------------------------------------------- helpers 04-06
B64URL = '''const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
function b64url(text) {
  const bytes = unescape(encodeURIComponent(text));
  let out = "";
  for (let i = 0; i < bytes.length; i += 3) {
    const a = bytes.charCodeAt(i), b = bytes.charCodeAt(i + 1), c = bytes.charCodeAt(i + 2);
    out += B64[a >> 2] + B64[((a & 3) << 4) | (b >> 4)];
    if (i + 1 < bytes.length) out += B64[((b & 15) << 2) | (c >> 6)];
    if (i + 2 < bytes.length) out += B64[c & 63];
  }
  return out;
}'''

NEGOTIATE = '''// The Industry Core contract of 02-Consume/07-10 in one go: catalog -> EDR negotiation -> EDR -> token
async function negotiate(assetId, dsp) {
  const mgmt = bru.getEnvVar("consumer_mgmt");
  const headers = { "X-Api-Key": bru.getEnvVar("connector_api_key"), "Content-Type": "application/json" };
  const catalog = await bru.sendRequest({ method: "POST", url: mgmt + "/catalog/request", headers: headers, data: {
    "@context": [ "https://w3id.org/edc/connector/management/v2" ], "@type": "CatalogRequest",
    counterPartyAddress: dsp, counterPartyId: bru.getEnvVar("provider_did"), protocol: "dataspace-protocol-http:2025-1",
    querySpec: { "@type": "QuerySpec", filterExpression: [
      { "@type": "Criterion", operandLeft: "https://w3id.org/edc/v0.0.1/ns/id", operator: "=", operandRight: assetId } ] }
  } });
  const ds = [].concat(catalog.data.dataset || []);
  if (ds.length !== 1) { throw new Error("Bob's catalog has no offer for " + assetId); }
  const negotiation = await bru.sendRequest({ method: "POST", url: mgmt + "/edrs", headers: headers, data: {
    "@context": [ "https://w3id.org/catenax/2025/9/policy/odrl.jsonld", "https://w3id.org/catenax/2025/9/policy/context.jsonld",
                  "https://w3id.org/edc/connector/management/v2" ],
    "@type": "ContractRequest", counterPartyAddress: dsp, protocol: "dataspace-protocol-http:2025-1",
    policy: { "@id": [].concat(ds[0].hasPolicy)[0]["@id"], "@type": "Offer", assigner: bru.getEnvVar("provider_did"), target: assetId,
      permission: [ { action: "use", constraint: [ { and: [
        { leftOperand: "Membership", operator: "eq", rightOperand: "active" },
        { leftOperand: "FrameworkAgreement", operator: "eq", rightOperand: "DataExchangeGovernance:1.0" },
        { leftOperand: "UsagePurpose", operator: "isAnyOf", rightOperand: [ "cx.core.industrycore:1" ] } ] } ] } ] }
  } });
  const negotiationId = negotiation.data["@id"];
  let rows = [];
  for (let i = 0; i < 20 && rows.length === 0; i++) {
    if (i > 0) { await bru.sleep(2000); }
    const r = await bru.sendRequest({ method: "POST", url: mgmt + "/edrs/request", headers: headers, data: {
      "@context": [ "https://w3id.org/edc/connector/management/v2" ], "@type": "QuerySpec",
      filterExpression: [ { "@type": "Criterion", operandLeft: "contractNegotiationId", operator: "=", operandRight: negotiationId } ] } });
    rows = Array.isArray(r.data) ? r.data : [];
  }
  if (rows.length === 0) { throw new Error("No EDR for " + assetId + " after 40 s"); }
  const edr = await bru.sendRequest({ method: "GET", headers: headers,
    url: mgmt + "/edrs/" + rows[0].transferProcessId + "/dataaddress?auto_refresh=true" });
  return edr.data;
}'''

CREATED = "2026-01-01T00:00:00.000Z"
PIECES2 = '{ "value": 2.0, "unit": "unit:piece" }'
PIECE1 = '{ "value": 1.0, "unit": "unit:piece" }'
VALIDITY = '{ "validFrom": "2026-01-01T00:00:00.000Z", "validTo": "2030-12-31T23:59:59.000Z" }'


def descriptor(k):
    id_short, semantic = ASPECTS[k]
    return f'''{{
  "id": "{{{{{k}_submodel_id}}}}",
  "idShort": "{id_short}",
  "semanticId": {{ "type": "ExternalReference", "keys": [ {{ "type": "GlobalReference", "value": "{semantic}" }} ] }},
  "endpoints": [
    {{
      "interface": "SUBMODEL-3.0",
      "protocolInformation": {{
        "href": "{{{{dataplane_internal}}}}/provider/{{{{{k}_submodel_id}}}}/submodel",
        "endpointProtocol": "HTTP",
        "endpointProtocolVersion": [ "1.1" ],
        "subprotocol": "DSP",
        "subprotocolBody": "id={{{{{k}_asset_id}}}};dspEndpoint={{{{provider_dsp}}}}",
        "subprotocolBodyEncoding": "plain",
        "securityAttributes": [ {{ "type": "NONE", "key": "NONE", "value": "NONE" }} ]
      }}
    }}
  ]
}}'''


def sid(name, value, subject):
    return (f'{{ "name": "{name}", "value": "{value}", "externalSubjectId": {{ "type": "ExternalReference", '
            f'"keys": [ {{ "type": "GlobalReference", "value": "{subject}" }} ] }} }}')


def twin_body(twin_var, id_short, ids, aspects):
    sids = ",\n    ".join(sid(*i) for i in ids)
    descs = ",\n".join(textwrap.indent(descriptor(k), "    ") for k in aspects)
    return f'''{{
  "id": "{{{{{twin_var}}}}}",
  "idShort": "{id_short}",
  "globalAssetId": "{{{{{twin_var}}}}}",
  "specificAssetIds": [
    {sids}
  ],
  "submodelDescriptors": [
{descs}
  ]
}}'''


def offer_aspect(fld, seq, k, name, payload, docs):
    """Bob stores an aspect's submodel (the request); the script makes it an asset and an Industry Core offer."""
    id_short, semantic = ASPECTS[k]
    request(fld, seq, name, "POST", "{{data_server}}/{{" + k + "_submodel_id}}", body=payload,
            before=need(f"{k}_submodel_id", "No ids for this run yet: send 01-Provide/01 first.") + f'\nbru.setVar("{k}_offered", "");',
            after=f'''// the submodel becomes an asset (like 01-Provide/03) and an offer under the Industry Core usage policy (like 01-Provide/09)
const headers = {{ "X-Api-Key": bru.getEnvVar("connector_api_key"), "Content-Type": "application/json" }};
const mgmt = bru.getEnvVar("provider_mgmt");
await bru.sendRequest({{ method: "POST", url: mgmt + "/assets", headers: headers, data: {{
  "@context": [ "https://w3id.org/edc/connector/management/v2" ], "@type": "Asset", "@id": bru.getVar("{k}_asset_id"),
  properties: {{
    description: "{id_short} of " + bru.getVar("part_id"),
    "http://purl.org/dc/terms/type": {{ "@id": "https://w3id.org/catenax/taxonomy#Submodel" }},
    "https://admin-shell.io/aas/3/0/HasSemantics/semanticId": {{ "@id": "{semantic}" }}
  }},
  dataAddress: {{ "@type": "DataAddress", type: "HttpData", baseUrl: bru.getEnvVar("data_server_internal") + "/" + bru.getVar("{k}_submodel_id"),
    proxyPath: "false", proxyQueryParams: "false", proxyMethod: "false", proxyBody: "false" }}
}} }});
await bru.sendRequest({{ method: "POST", url: mgmt + "/contractdefinitions", headers: headers, data: {{
  "@context": [ "https://w3id.org/edc/connector/management/v2" ], "@type": "ContractDefinition", "@id": bru.getVar("{k}_contract_id"),
  accessPolicyId: bru.getVar("access_policy_id"), contractPolicyId: bru.getVar("pti_policy_id"),
  assetsSelector: [ {{ "@type": "Criterion", operandLeft: "https://w3id.org/edc/v0.0.1/ns/id", operator: "=", operandRight: bru.getVar("{k}_asset_id") }} ]
}} }});
bru.setVar("{k}_offered", "yes");''',
            tests=f'''test("submodel stored (2xx)", function () {{ expect(res.getStatus()).to.be.within(200, 299); }});
test("asset and Industry Core offer created", function () {{ expect(bru.getVar("{k}_offered")).to.equal("yes"); }});''',
            docs=f"""
**Who:** Bob → his submodel server (`POST /<submodel id>`); the script → his connector (`POST /v4/assets`,
`POST /v4/contractdefinitions`).

**What:** {docs}

The aspect is a **{id_short}** (`{semantic}`). Like PartTypeInformation it becomes an asset of its own and an offer
under the access policy (Alice only) and the Industry Core usage policy (`cx.core.industrycore:1`).
""")


def read_twin(fld, seq, name, b64_expr, twin_var, twin_type, visible, aspects, docs, before_extra=""):
    checks = "\n".join(f'test("{n} is visible to Alice", function () {{ expect(ids.{n}).to.equal(bru.getVar("{v}")); }});'
                       for n, v in visible)
    found = "\n".join(f'aspect("{k}", "{ASPECTS[k][1]}", "{ASPECTS[k][0]}");' for k in aspects)
    request(fld, seq, name, "GET", "{{dtr_endpoint}}/shell-descriptors/" + b64_expr, headers=[("Authorization", "{{dtr_token}}")],
            before=need("dtr_token", "No registry token yet: run 02-Consume first.") + before_extra,
            tests=f'''const twin = res.getBody() || {{}};
const ids = {{}};
(twin.specificAssetIds || []).forEach(function (s) {{ ids[s.name] = s.value; }});
test("status 200", function () {{ expect(res.getStatus()).to.equal(200); }});
test("globalAssetId is the Catena-X id", function () {{ expect(twin.globalAssetId).to.equal(bru.getVar("{twin_var}")); }});
test("digitalTwinType is {twin_type}", function () {{ expect(ids.digitalTwinType).to.equal("{twin_type}"); }});
{checks}
// where each aspect is: href, and the asset at Bob's connector (subprotocolBody)
function aspect(k, semantic, idShort) {{
  const sm = (twin.submodelDescriptors || []).filter(function (d) {{ return JSON.stringify(d.semanticId).indexOf(semantic) >= 0; }});
  test("one " + idShort + " submodel", function () {{ expect(sm.length).to.equal(1); }});
  if (sm.length !== 1) return;
  const pi = sm[0].endpoints[0].protocolInformation;
  const body = {{}};
  pi.subprotocolBody.split(";").forEach(function (kv) {{ const i = kv.indexOf("="); body[kv.slice(0, i)] = kv.slice(i + 1); }});
  test(idShort + ": subprotocolBody names the asset and Bob's DSP endpoint", function () {{
    expect(body.id).to.equal(bru.getVar(k + "_asset_id"));
    expect(body.dspEndpoint).to.equal(bru.getEnvVar("provider_dsp"));
  }});
  bru.setVar(k + "_href", pi.href);
  bru.setVar(k + "_asset_from_twin", body.id);
  bru.setVar(k + "_dsp", body.dspEndpoint);
}}
{found}''', docs=docs)


def fetch_aspect(fld, seq, k, name, tests, docs, after=None):
    id_short = ASPECTS[k][0]
    request(fld, seq, name, "GET", "{{" + k + "_href_public}}", headers=[("Authorization", "{{" + k + "_token}}")],
            before=need(f"{k}_asset_from_twin", f"No {id_short} descriptor yet: send the request that reads its twin first.") + "\n" + NEGOTIATE + f'''
const edr = await negotiate(bru.getVar("{k}_asset_from_twin"), bru.getVar("{k}_dsp"));
bru.setVar("{k}_token", edr.authorization);
bru.setVar("{k}_edr_endpoint", edr.endpoint);
bru.setVar("{k}_href_public", bru.getVar("{k}_href").replace(bru.getEnvVar("dataplane_internal"), bru.getEnvVar("dataplane_public")));''',
            after=after,
            tests=f'''const b = res.getBody() || {{}};
test("status 200", function () {{ expect(res.getStatus()).to.equal(200); }});
test("the twin's href lies on the data plane of the EDR", function () {{ expect(bru.getVar("{k}_href").indexOf(bru.getVar("{k}_edr_endpoint"))).to.equal(0); }});
''' + tests,
            docs=f"""
**Who:** Alice → her connector (script: catalog, EDR negotiation, EDR) → **Bob's data plane** (`GET <href>` with the token).

**What:** {docs}

**Script:** the pre-request script does what 02-Consume/07-10 do one request at a time: find the offer of the asset the
twin names, negotiate it under `cx.core.industrycore:1`, wait for the EDR and take its token.
""")


# ---------------------------------------------------------------------------------------------------------------- 04
folder("04-Partner", 5, """
# 04 · Partner: Charlie may use the registry, but sees nothing he was not given

**Actor: partner Charlie** (`BPNL000000000003`), a second consumer with a connector of his own (`localhost:39181`).
Bob's registry offer names Alice **and** Charlie (01-Provide/05); the PartTypeInformation offer names Alice only, and the
twin's part number is released to Alice only.

```
01 Charlie's catalog     the registry offer, not the PartTypeInformation offer
02–04 registry contract + EDR (cx.core.digitalTwinRegistry:1)
05 lookup by part number, claiming to be Alice (Edc-Bpn)  ->  no twin
06 read the twin by id                                     ->  only what is public
07 the PartTypeInformation offer, with Alice's offer id    ->  TERMINATED
```

The registry decides by the BPN Bob's data plane puts in `Edc-Bpn`, taken from the contract's counterparty. A header
Charlie sends himself is not passed on.
""")
request("04-Partner", 1, "Charlie's catalog shows the registry, not the submodel", "POST", "{{partner_mgmt}}/catalog/request",
        headers=API_KEY,
        body=catalog_body('{ "@type": "Criterion", "operandLeft": "https://w3id.org/edc/v0.0.1/ns/id", "operator": "in", "operandRight": [ "{{dtr_asset_id}}", "{{pti_asset_id}}" ] }'),
        before=need("dtr_asset_id", "No offers for this run yet: run 01-Provide first."),
        tests='''const ds = [].concat(res.getBody().dataset || []);
const ids = ds.map(function (d) { return d["@id"] || d.id; });
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("the registry offer is there", function () { expect(ids).to.include(bru.getVar("dtr_asset_id")); });
test("the PartTypeInformation offer is not", function () { expect(ids).to.not.include(bru.getVar("pti_asset_id")); });
const mine = ds.filter(function (d) { return (d["@id"] || d.id) === bru.getVar("dtr_asset_id"); });
if (mine.length === 1) { bru.setVar("partner_dtr_offer_id", [].concat(mine[0].hasPolicy)[0]["@id"]); }''',
        docs="""
**Who:** Charlie → his connector (`POST /v4/catalog/request`) → Bob's connector over DSP.

**What:** Charlie asks for both of this run's assets by id. Bob's connector evaluates each offer's **access policy**
against Charlie's credentials: his BPN is in the registry's access policy, not in the PartTypeInformation's, so he sees
one offer.
""")
request("04-Partner", 2, "Charlie signs the registry contract (EDR)", "POST", "{{partner_mgmt}}/edrs", headers=API_KEY,
        body=edr_request("partner_dtr_offer_id", "dtr_asset_id", "cx.core.digitalTwinRegistry:1"),
        before=need("partner_dtr_offer_id", "No registry offer for Charlie yet: send 04-Partner/01 first."),
        tests='''test("negotiation started (200)", function () { expect(res.getStatus()).to.equal(200); });
bru.setVar("partner_negotiation_id", res.getBody()["@id"]);
bru.setVar("partner_transfer_id", "");''',
        docs="**What:** the same registry contract Alice signed in 02-Consume/02, now from Charlie's connector.")
request("04-Partner", 3, "Wait for Charlie's registry EDR", "POST", "{{partner_mgmt}}/edrs/request", headers=API_KEY,
        body=edr_query("partner"),
        before=need("partner_negotiation_id", "No negotiation yet: send 04-Partner/02 first.") + '\nbru.setVar("partner_transfer_id", "");',
        after=wait_edr("partner", "partner_mgmt"),
        tests='''test("EDR ready (after " + bru.getVar("partner_poll_attempt") + " request(s))", function () { expect(bru.getVar("partner_edr_ready")).to.equal("yes"); });
test("contract agreed", function () { expect(bru.getVar("partner_agreement_id")).to.be.a("string").and.not.empty; });''',
        docs="**What:** Charlie holds a registry contract: the registry itself is open to him.")
request("04-Partner", 4, "Get Charlie's registry address and token", "GET",
        "{{partner_mgmt}}/edrs/{{partner_transfer_id}}/dataaddress?auto_refresh=true", headers=API_KEY,
        before=find_edr("partner", "dtr_asset_id", "04-Partner/02 and 03", "partner_mgmt"),
        tests='''const b = res.getBody() || {};
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("endpoint is Bob's data plane", function () { expect(b.endpoint).to.contain(bru.getEnvVar("dataplane_internal")); });
test("token present", function () { expect(b.authorization).to.be.a("string").and.not.empty; });
if (b.endpoint && b.authorization) {
  bru.setVar("partner_dtr_endpoint", b.endpoint.replace(bru.getEnvVar("dataplane_internal"), bru.getEnvVar("dataplane_public")));
  bru.setVar("partner_dtr_token", b.authorization);
}''',
        docs="**What:** Charlie's token for Bob's data plane. Bob's data plane knows it was issued for Charlie's DID.")
request("04-Partner", 5, "Claiming to be Alice, Charlie finds no twin", "GET",
        "{{partner_dtr_endpoint}}/lookup/shells?assetIds={{lookup_part}}",
        headers=[("Authorization", "{{partner_dtr_token}}"), ("Edc-Bpn", "{{consumer_bpn}}")],
        before=need("partner_dtr_token", "No registry token for Charlie yet: send 04-Partner/04 first."),
        tests='''test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("no twin: the part number was released to Alice only", function () { expect(res.getBody().result).to.eql([]); });''',
        docs="""
**Who:** Charlie → **Bob's data plane** → Bob's registry, with `Edc-Bpn: BPNL000000000002` (Alice's BPN) in his request.

**What:** the lookup Alice made in 02-Consume/05, same part number. Bob's data plane (`tx-data-proxy`) drops Charlie's
`Edc-Bpn` and sets the BPN of the contract's counterparty, Charlie's. For Charlie the part number matches nothing.
""")
request("04-Partner", 6, "Charlie sees only what is public", "GET", "{{partner_dtr_endpoint}}/shell-descriptors/{{twin_id_b64}}",
        headers=[("Authorization", "{{partner_dtr_token}}"), ("Edc-Bpn", "{{consumer_bpn}}")],
        before=need("partner_dtr_token", "No registry token for Charlie yet: send 04-Partner/04 first."),
        tests='''const names = (res.getBody().specificAssetIds || []).map(function (s) { return s.name; });
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("digitalTwinType is public", function () { expect(names).to.include("digitalTwinType"); });
test("no manufacturerPartId: released to Alice only", function () { expect(names).to.not.include("manufacturerPartId"); });
test("no customerPartId: released to another customer only", function () { expect(names).to.not.include("customerPartId"); });
test("nothing but public ids", function () {
  names.forEach(function (n) { expect(["manufacturerId", "digitalTwinType"]).to.include(n); });
});''',
        docs="""
**What:** reading the twin by id works (the registry contract allows it), but only the ids marked `PUBLIC_READABLE`
come back. Alice's part number and the other customer's id stay hidden, whatever Charlie claims in `Edc-Bpn`.
""")
request("04-Partner", 7, "Charlie cannot sign the PartTypeInformation contract", "POST", "{{partner_mgmt}}/edrs",
        headers=API_KEY, body=edr_request("pti_offer_id", "pti_asset_id", "cx.core.industrycore:1"),
        before=need("pti_offer_id", "No PartTypeInformation offer id yet: run 02-Consume first."),
        after='''// the negotiation starts (200) and fails at Bob's connector: wait for its final state
const id = res.getBody()["@id"];
let state = "";
for (let i = 0; i < 20 && ["TERMINATED", "FINALIZED"].indexOf(state) < 0; i++) {
  await bru.sleep(1000);
  const r = await bru.sendRequest({
    method: "GET",
    url: bru.getEnvVar("partner_mgmt") + "/contractnegotiations/" + id + "/state",
    headers: { "X-Api-Key": bru.getEnvVar("connector_api_key") }
  });
  state = (r && r.data && r.data.state) || "";
}
bru.setVar("partner_pti_state", state);''',
        tests='''test("negotiation accepted for processing (200)", function () { expect(res.getStatus()).to.equal(200); });
test("negotiation TERMINATED, no agreement", function () { expect(bru.getVar("partner_pti_state")).to.equal("TERMINATED"); });''',
        docs="""
**What:** Charlie never saw the PartTypeInformation offer, so he uses the offer id from Alice's catalog. Bob's connector
checks the **access policy** again at negotiation and terminates it: an offer id is no ticket.
""")

# ---------------------------------------------------------------------------------------------------------------- 05
folder("05-BOM-as-planned", 6, """
# 05 · Bill of material as planned (CX-0126)

**Bob** adds a child part type, a screw built into the sensor housing twice, and describes the relation from both
sides. **Alice** follows it from the housing down to the screw and back.

```
twin  sensor housing (PartType, 01-Provide)
  └─ SingleLevelBomAsPlanned 3.0.0     childItems:  screw x 2
twin  screw (PartType)
  └─ SingleLevelUsageAsPlanned 2.0.0   parentItems: sensor housing, customers: Alice
```

Bob: 01–04. Alice: 05–08, with the registry token of 02-Consume.
""")
offer_aspect("05-BOM-as-planned", 1, "bom", "Offer the SingleLevelBomAsPlanned", f'''{{
  "catenaXId": "{{{{twin_id}}}}",
  "childItems": [
    {{
      "catenaXId": "{{{{child_twin_id}}}}",
      "quantity": {PIECES2},
      "businessPartner": "{{{{provider_bpn}}}}",
      "createdOn": "{CREATED}",
      "lastModifiedOn": "{CREATED}",
      "validityPeriod": {VALIDITY}
    }}
  ]
}}''', "the sensor housing's **single-level bill of material as planned**: one child item, the screw twin, two pieces per housing.")
offer_aspect("05-BOM-as-planned", 2, "usage", "Offer the screw's SingleLevelUsageAsPlanned", f'''{{
  "catenaXId": "{{{{child_twin_id}}}}",
  "parentItems": [
    {{
      "catenaXId": "{{{{twin_id}}}}",
      "quantity": {PIECES2},
      "businessPartner": "{{{{provider_bpn}}}}",
      "createdOn": "{CREATED}",
      "lastModifiedOn": "{CREATED}",
      "validityPeriod": {VALIDITY}
    }}
  ],
  "customers": [ "{{{{consumer_bpn}}}}" ]
}}''', "the screw's **single-level usage as planned**, the bill of material read upwards: it goes into the sensor housing, for customer Alice.")
request("05-BOM-as-planned", 3, "Add the bill of material to the housing's twin", "POST",
        "{{dtr_api}}/shell-descriptors/{{twin_id_b64}}/submodel-descriptors", headers=[("Edc-Bpn", "{{provider_bpn}}")],
        body=descriptor("bom"),
        tests='''test("descriptor added (201)", function () { expect(res.getStatus()).to.equal(201); });
test("SingleLevelBomAsPlanned", function () { expect(res.getBody().idShort).to.equal("SingleLevelBomAsPlanned"); });''',
        docs="""
**Who:** Bob → his registry (`POST /shell-descriptors/<twin>/submodel-descriptors`).

**What:** a twin grows with its data: the housing from 01-Provide gets a second submodel descriptor.
""")
request("05-BOM-as-planned", 4, "Register the screw's twin", "POST", "{{dtr_api}}/shell-descriptors",
        headers=[("Edc-Bpn", "{{provider_bpn}}")],
        body=twin_body("child_twin_id", "sensor-housing-screw-{{run_id}}",
                       [("manufacturerId", "{{provider_bpn}}", "{{consumer_bpn}}"),
                        ("manufacturerPartId", "{{child_part_id}}", "{{consumer_bpn}}"),
                        ("digitalTwinType", "PartType", "PUBLIC_READABLE")], ["usage"]),
        tests='''test("twin registered (201)", function () { expect(res.getStatus()).to.equal(201); });
test("id is the screw's Catena-X id", function () { expect(res.getBody().id).to.equal(bru.getVar("child_twin_id")); });''',
        docs="""
**Who:** Bob → his registry (`POST /shell-descriptors`).

**What:** the screw is a **part type** of its own: a PartType twin with its part number (for Alice) and its usage as
planned.
""")
read_twin("05-BOM-as-planned", 5, "Alice reads the housing's bill of material descriptor", "{{twin_id_b64}}", "twin_id",
          "PartType", [("manufacturerPartId", "part_id")], ["bom"], docs="""
**Who:** Alice → Bob's data plane → Bob's registry, with the registry token of 02-Consume.

**What:** the twin Alice found by part number in 02-Consume now names a SingleLevelBomAsPlanned as well.
""")
fetch_aspect("05-BOM-as-planned", 6, "bom", "Fetch the SingleLevelBomAsPlanned", '''test("catenaXId is the housing's twin", function () { expect(b.catenaXId).to.equal(bru.getVar("twin_id")); });
const item = (b.childItems || [])[0] || {};
test("one child item: the screw's twin", function () {
  expect(b.childItems).to.have.length(1);
  expect(item.catenaXId).to.equal(bru.getVar("child_twin_id"));
});
test("two pieces per housing, from Bob", function () {
  expect(item.quantity).to.eql({ value: 2.0, unit: "unit:piece" });
  expect(item.businessPartner).to.equal(bru.getEnvVar("provider_bpn"));
});
test("valid from 2026 to 2030", function () { expect(item.validityPeriod.validFrom).to.match(/^2026-/); });''',
             "the bill of material. Its child item is a **Catena-X id**: the next twin to look up.",
             after=B64URL + '''
const first = ((res.getBody() || {}).childItems || [])[0];
if (first) { bru.setVar("child_from_bom_b64", b64url(first.catenaXId)); }''')
read_twin("05-BOM-as-planned", 7, "Alice follows the child item to the screw's twin", "{{child_from_bom_b64}}", "child_twin_id",
          "PartType", [("manufacturerPartId", "child_part_id")], ["usage"],
          before_extra='\n' + need("child_from_bom_b64", "No child item yet: send 05-BOM-as-planned/06 first."), docs="""
**Who:** Alice → Bob's data plane → Bob's registry (`GET /shell-descriptors/<child item's catenaXId>`).

**What:** the id from the bill of material leads to the screw's twin: a part type with its own part number and its
usage as planned.
""")
fetch_aspect("05-BOM-as-planned", 8, "usage", "Fetch the screw's SingleLevelUsageAsPlanned", '''test("catenaXId is the screw's twin", function () { expect(b.catenaXId).to.equal(bru.getVar("child_twin_id")); });
test("the parent item is the housing: the way back up", function () {
  expect(b.parentItems).to.have.length(1);
  expect(b.parentItems[0].catenaXId).to.equal(bru.getVar("twin_id"));
});
test("planned for customer Alice", function () { expect(b.customers).to.include(bru.getEnvVar("consumer_bpn")); });''',
             "the usage as planned names the housing as **parent**: the bill of material holds from both ends.")

# ---------------------------------------------------------------------------------------------------------------- 06
folder("06-Serialized-parts", 7, """
# 06 · Serialized parts and the bill of material as built (CX-0127)

**Bob** builds one sensor housing with serial number `SN-<run>-1` and one serialized screw into it. **Alice** finds the
housing by part number and serial number and follows the bill of material as built.

```
twin  housing SN-<run>-1  (PartInstance)
  ├─ SerialPart 3.0.0               partInstanceId, part type, manufacturing date and site
  └─ SingleLevelBomAsBuilt 3.0.0    childItems: screw SN-SCREW-<run>-1
twin  screw SN-SCREW-<run>-1  (PartInstance)
  ├─ SerialPart 3.0.0
  └─ SingleLevelUsageAsBuilt 3.0.0  parentItems: housing SN-<run>-1
```

Bob: 01–06. Alice: 07–13, with the registry token of 02-Consume.
""")


def serial_payload(twin_var, serial_var, part_var, name):
    return f'''{{
  "catenaXId": "{{{{{twin_var}}}}}",
  "localIdentifiers": [
    {{ "key": "manufacturerId", "value": "{{{{provider_bpn}}}}" }},
    {{ "key": "partInstanceId", "value": "{{{{{serial_var}}}}}" }}
  ],
  "manufacturingInformation": {{
    "date": "{CREATED}",
    "country": "DEU",
    "sites": [ {{ "catenaXsiteId": "BPNS000000000001", "function": "production" }} ]
  }},
  "partTypeInformation": {{ "manufacturerPartId": "{{{{{part_var}}}}}", "nameAtManufacturer": "{name}" }}
}}'''


offer_aspect("06-Serialized-parts", 1, "serial", "Offer the housing's SerialPart",
             serial_payload("instance_twin_id", "serial_number", "part_id", "Sensor housing"),
             "one **serialized** sensor housing: its serial number (`partInstanceId`), its part type and where and when it was made.")
offer_aspect("06-Serialized-parts", 2, "bom_built", "Offer the housing's SingleLevelBomAsBuilt", f'''{{
  "catenaXId": "{{{{instance_twin_id}}}}",
  "childItems": [
    {{
      "catenaXId": "{{{{screw_twin_id}}}}",
      "quantity": {PIECE1},
      "businessPartner": "{{{{provider_bpn}}}}",
      "hasAlternatives": false,
      "createdOn": "{CREATED}",
      "lastModifiedOn": "{CREATED}"
    }}
  ]
}}''', "the bill of material **as built**: which serialized screw went into this very housing. `hasAlternatives: false`: no other screw could have.")
offer_aspect("06-Serialized-parts", 3, "screw_serial", "Offer the screw's SerialPart",
             serial_payload("screw_twin_id", "screw_serial_number", "child_part_id", "Sensor housing screw"),
             "the serialized screw.")
offer_aspect("06-Serialized-parts", 4, "usage_built", "Offer the screw's SingleLevelUsageAsBuilt", f'''{{
  "catenaXId": "{{{{screw_twin_id}}}}",
  "parentItems": [
    {{
      "catenaXId": "{{{{instance_twin_id}}}}",
      "quantity": {PIECE1},
      "businessPartner": "{{{{provider_bpn}}}}",
      "isOnlyPotentialParent": false,
      "createdOn": "{CREATED}",
      "lastModifiedOn": "{CREATED}"
    }}
  ],
  "customers": [ "{{{{consumer_bpn}}}}" ]
}}''', "the screw's usage **as built**: the housing it went into. `isOnlyPotentialParent: false`: certainly that one.")
request("06-Serialized-parts", 5, "Register the housing's part instance twin", "POST", "{{dtr_api}}/shell-descriptors",
        headers=[("Edc-Bpn", "{{provider_bpn}}")],
        body=twin_body("instance_twin_id", "sensor-housing-{{run_id}}-sn1",
                       [("manufacturerId", "{{provider_bpn}}", "PUBLIC_READABLE"),
                        ("manufacturerPartId", "{{part_id}}", "{{consumer_bpn}}"),
                        ("partInstanceId", "{{serial_number}}", "{{consumer_bpn}}"),
                        ("digitalTwinType", "PartInstance", "PUBLIC_READABLE")], ["serial", "bom_built"]),
        tests='''test("twin registered (201)", function () { expect(res.getStatus()).to.equal(201); });
test("two submodels: SerialPart, SingleLevelBomAsBuilt", function () {
  expect(res.getBody().submodelDescriptors.map(function (d) { return d.idShort; }).sort()).to.eql(["SerialPart", "SingleLevelBomAsBuilt"]);
});''',
        docs="""
**Who:** Bob → his registry (`POST /shell-descriptors`).

**What:** a **PartInstance** twin: same part number as the part type of 01-Provide, plus the serial number
(`partInstanceId`), both released to Alice.
""")
request("06-Serialized-parts", 6, "Register the screw's part instance twin", "POST", "{{dtr_api}}/shell-descriptors",
        headers=[("Edc-Bpn", "{{provider_bpn}}")],
        body=twin_body("screw_twin_id", "sensor-housing-screw-{{run_id}}-sn1",
                       [("manufacturerId", "{{provider_bpn}}", "PUBLIC_READABLE"),
                        ("manufacturerPartId", "{{child_part_id}}", "{{consumer_bpn}}"),
                        ("partInstanceId", "{{screw_serial_number}}", "{{consumer_bpn}}"),
                        ("digitalTwinType", "PartInstance", "PUBLIC_READABLE")], ["screw_serial", "usage_built"]),
        tests='test("twin registered (201)", function () { expect(res.getStatus()).to.equal(201); });',
        docs="**What:** the serialized screw's twin, with its SerialPart and its usage as built.")
request("06-Serialized-parts", 7, "Alice finds the housing by part and serial number", "GET",
        "{{dtr_endpoint}}/lookup/shells?assetIds={{lookup_part}}&assetIds={{lookup_serial}}&assetIds={{lookup_part_instance}}",
        headers=[("Authorization", "{{dtr_token}}")],
        before=need("dtr_token", "No registry token yet: run 02-Consume first."),
        tests='''test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("exactly the housing's part instance twin", function () { expect(res.getBody().result).to.eql([bru.getVar("instance_twin_id")]); });''',
        docs="""
**Who:** Alice → Bob's data plane → Bob's registry (`GET /lookup/shells`, three asset ids).

**What:** how a customer finds **one** serialized part: part number + serial number + `digitalTwinType=PartInstance`.
All three must match, so the part type twin of 01-Provide (same part number) is not in the result.
""")
read_twin("06-Serialized-parts", 8, "Alice reads the housing's part instance twin", "{{instance_twin_id_b64}}", "instance_twin_id",
          "PartInstance", [("manufacturerPartId", "part_id"), ("partInstanceId", "serial_number")], ["serial", "bom_built"], docs="""
**What:** the part instance twin: its ids for Alice and two submodels, SerialPart and SingleLevelBomAsBuilt.
""")
fetch_aspect("06-Serialized-parts", 9, "serial", "Fetch the housing's SerialPart", '''const local = {};
(b.localIdentifiers || []).forEach(function (l) { local[l.key] = l.value; });
test("catenaXId is the part instance twin", function () { expect(b.catenaXId).to.equal(bru.getVar("instance_twin_id")); });
test("partInstanceId is the serial number, manufacturerId is Bob", function () {
  expect(local.partInstanceId).to.equal(bru.getVar("serial_number"));
  expect(local.manufacturerId).to.equal(bru.getEnvVar("provider_bpn"));
});
test("of the part type with Alice's part number", function () { expect(b.partTypeInformation.manufacturerPartId).to.equal(bru.getVar("part_id")); });
test("made in Germany at a Bob site", function () {
  expect(b.manufacturingInformation.country).to.equal("DEU");
  expect(b.manufacturingInformation.sites[0].catenaXsiteId).to.match(/^BPNS/);
});''', "the SerialPart: which part type this instance is, its serial number, where and when it was made.")
fetch_aspect("06-Serialized-parts", 10, "bom_built", "Fetch the housing's SingleLevelBomAsBuilt", '''const item = (b.childItems || [])[0] || {};
test("catenaXId is the part instance twin", function () { expect(b.catenaXId).to.equal(bru.getVar("instance_twin_id")); });
test("one child item: the serialized screw's twin", function () {
  expect(b.childItems).to.have.length(1);
  expect(item.catenaXId).to.equal(bru.getVar("screw_twin_id"));
});
test("exactly this screw: hasAlternatives false, one piece", function () {
  expect(item.hasAlternatives).to.equal(false);
  expect(item.quantity).to.eql({ value: 1.0, unit: "unit:piece" });
});''', "the bill of material as built of **this** housing.",
             after=B64URL + '''
const first = ((res.getBody() || {}).childItems || [])[0];
if (first) { bru.setVar("screw_from_bom_b64", b64url(first.catenaXId)); }''')
read_twin("06-Serialized-parts", 11, "Alice follows the child item to the screw's twin", "{{screw_from_bom_b64}}", "screw_twin_id",
          "PartInstance", [("manufacturerPartId", "child_part_id"), ("partInstanceId", "screw_serial_number")],
          ["screw_serial", "usage_built"],
          before_extra='\n' + need("screw_from_bom_b64", "No child item yet: send 06-Serialized-parts/10 first."), docs="""
**What:** the id from the bill of material as built leads to the serialized screw's twin.
""")
fetch_aspect("06-Serialized-parts", 12, "screw_serial", "Fetch the screw's SerialPart", '''const local = {};
(b.localIdentifiers || []).forEach(function (l) { local[l.key] = l.value; });
test("partInstanceId is the screw's serial number", function () { expect(local.partInstanceId).to.equal(bru.getVar("screw_serial_number")); });
test("of the screw's part type (05-BOM-as-planned)", function () { expect(b.partTypeInformation.manufacturerPartId).to.equal(bru.getVar("child_part_id")); });''',
             "the screw's SerialPart: an instance of the screw part type of 05.")
fetch_aspect("06-Serialized-parts", 13, "usage_built", "Fetch the screw's SingleLevelUsageAsBuilt", '''const parent = (b.parentItems || [])[0] || {};
test("catenaXId is the screw's twin", function () { expect(b.catenaXId).to.equal(bru.getVar("screw_twin_id")); });
test("the parent is the housing it was built into", function () {
  expect(b.parentItems).to.have.length(1);
  expect(parent.catenaXId).to.equal(bru.getVar("instance_twin_id"));
});
test("certainly that housing: isOnlyPotentialParent false", function () { expect(parent.isOnlyPotentialParent).to.equal(false); });
test("for customer Alice", function () { expect(b.customers).to.include(bru.getEnvVar("consumer_bpn")); });''',
             "the way back up: from the screw to the housing it was built into. This is what traceability follows in a recall.")

# ---------------------------------------------------------------------------------------------------------------- 07
folder("07-Cleanup", 8, """
# 07 · Cleanup: Bob withdraws the twins and the offers

Assets referenced by an agreement stay (409): contracts keep their history.
""")
twins = [("twin_id_b64", "part type twin of the housing"), ("child_twin_id_b64", "part type twin of the screw"),
         ("instance_twin_id_b64", "part instance twin of the housing"), ("screw_twin_id_b64", "part instance twin of the screw")]
cleanup = ([("dtr_api", "shell-descriptors", var, what, [("Edc-Bpn", "{{provider_bpn}}")]) for var, what in twins]
           + [("provider_mgmt", "contractdefinitions", "dtr_contract_id", "registry contract definition", API_KEY),
              ("provider_mgmt", "contractdefinitions", "pti_contract_id", "PartTypeInformation contract definition", API_KEY)]
           + [("provider_mgmt", "contractdefinitions", f"{k}_contract_id", f"{ASPECTS[k][0]} contract definition"
               + (" of the screw" if k == "screw_serial" else ""), API_KEY) for k in ASPECTS]
           + [("provider_mgmt", "policydefinitions", "dtr_policy_id", "registry usage policy", API_KEY),
              ("provider_mgmt", "policydefinitions", "pti_policy_id", "Industry Core usage policy", API_KEY),
              ("provider_mgmt", "policydefinitions", "access_policy_id", "access policy", API_KEY),
              ("provider_mgmt", "policydefinitions", "dtr_access_policy_id", "registry access policy", API_KEY)])
for seq, (base, kind, var, what, headers) in enumerate(cleanup, 1):
    request("07-Cleanup", seq, f"Delete the {what}", "DELETE", "{{" + base + "}}/" + kind + "/{{" + var + "}}",
            headers=headers, tests='test("deleted (204)", function () { expect(res.getStatus()).to.equal(204); });',
            docs=f"**What:** withdraws the {what}.")
for seq, (var, what) in enumerate([("dtr_asset_id", "registry asset"), ("pti_asset_id", "PartTypeInformation asset")], len(cleanup) + 1):
    request("07-Cleanup", seq, f"Try to delete the {what}", "DELETE", "{{provider_mgmt}}/assets/{{" + var + "}}",
            headers=API_KEY,
            tests='test("kept (409): an agreement references it", function () { expect(res.getStatus()).to.equal(409); });',
            docs=f"**What:** the {what} is referenced by an agreement, so Bob's connector keeps it (409).")


# ---------------------------------------------------------------------------------------------------------------- 08
def poll_state(mgmt, kind, id_var, wanted, out_var, tries=30):
    """After-response script: ask GET /<kind>/<id>/state again until it is one of `wanted` (or a terminal state)."""
    stops = sorted(set(wanted) | {"TERMINATED", "FINALIZED"} if kind == "contractnegotiations" else set(wanted) | {"TERMINATED"})
    return f'''// The state machines run asynchronously: ask again, up to {tries} times, 1 s apart.
const stops = {stops!r};
let state = (res.getBody() || {{}}).state;
let attempt = 1;
while (stops.indexOf(state) < 0 && attempt < {tries}) {{
  await bru.sleep(1000);
  attempt += 1;
  const r = await bru.sendRequest({{
    method: "GET",
    url: bru.getEnvVar("{mgmt}") + "/{kind}/" + bru.getVar("{id_var}") + "/state",
    headers: {{ "X-Api-Key": bru.getEnvVar("connector_api_key") }}
  }});
  state = r && r.data && r.data.state;
}}
bru.setVar("{out_var}", state || "");
bru.setVar("{out_var}_attempts", attempt);'''.replace("'", '"')


def by_id(field, var):
    return f'''{{
  "@context": [ {MGMT_CTX} ],
  "@type": "QuerySpec",
  "filterExpression": [
    {{ "@type": "Criterion", "operandLeft": "{field}", "operator": "=", "operandRight": "{{{{{var}}}}}" }}
  ]
}}'''


def transfer_body(agreement_var):
    return f'''{{
  "@context": [ {MGMT_CTX} ],
  "@type": "TransferRequest",
  "counterPartyAddress": "{{{{provider_dsp}}}}",
  "protocol": "dataspace-protocol-http:2025-1",
  "contractId": "{{{{{agreement_var}}}}}",
  "transferType": "HttpData-PULL"
}}'''


def reason(kind, text):
    return f'''{{
  "@context": [ {MGMT_CTX} ],
  "@type": "{kind}",
  "reason": "{text}"
}}'''


NEG = "08-Negotiation-step-by-step"
folder(NEG, 9, """
# 08 · Negotiation step by step: contract, agreement and transfer through the Management API v4

02-Consume signs its contracts with the Tractus-X **EDR negotiation** (`POST /v4/edrs`), which runs the contract
negotiation and the transfer in one go. This folder does the same **step by step** with the EDC Management API v4,
and walks every state Alice and Bob can see on the way:

```
Bob      asset + access policy (Alice) + usage policy (cx.core.industrycore:1) + contract definition
Alice    catalog ─> offer id
         POST /contractnegotiations ─> REQUESTED … AGREED … FINALIZED ─> agreement
         agreement: by negotiation, by id, its negotiation; Bob sees the same agreement
         POST /transferprocesses (HttpData-PULL) ─> STARTED ─> EDR ─> data
         terminate ─> TERMINATED
Bob      retire the agreement ─> Alice's next transfer is refused; unretire
Bob      withdraw the offer; the asset stays (409), the agreement references it
```

The folder sets up and removes its own offer, so it runs on its own or after 07-Cleanup.

**Not here: suspend and resume.** `POST /v4/transferprocesses/{id}/suspend` works (SUSPENDED on both sides), but
on this stack a suspended transfer cannot be ended: siglet answers a **resume** with 500 "SDK error" (Bob's transfer
goes to TERMINATING, Alice's stays RESUMED), and a **terminate** of the suspended transfer the same way (Alice's
transfer stays TERMINATING, Bob's SUSPENDED). Each run would leave a stuck transfer behind, so the folder does not
suspend.
""")
request(NEG, 1, "Bob stores a PartTypeInformation submodel", "POST", "{{data_server}}/{{neg_submodel_id}}",
        body='''{
  "catenaXId": "{{neg_twin_id}}",
  "partTypeInformation": {
    "manufacturerPartId": "{{neg_part_id}}",
    "nameAtManufacturer": "Sensor housing (negotiated step by step)",
    "partClassification": [
      { "classificationStandard": "IEC", "classificationID": "61360-2:2012", "classificationDescription": "Generic part classification" }
    ]
  }
}''',
        before='''// Fresh ids for this folder, so it runs on its own and again and again.
const run = Date.now().toString(36);
const hex = function (n) { let s = ""; while (s.length < n) s += Math.floor(Math.random() * 16).toString(16); return s; };
const uuid = function () { return hex(8) + "-" + hex(4) + "-4" + hex(3) + "-a" + hex(3) + "-" + hex(12); };
bru.setVar("neg_run_id", run);
bru.setVar("neg_submodel_id", "urn:uuid:" + uuid());
bru.setVar("neg_twin_id", "urn:uuid:" + uuid());
bru.setVar("neg_part_id", "IC-NEG-" + run.toUpperCase());
bru.setVar("neg_asset_id", "ic-neg-" + run);
bru.setVar("neg_access_policy_id", "ic-neg-access-" + run);
bru.setVar("neg_usage_policy_id", "ic-neg-usage-" + run);
bru.setVar("neg_contract_id", "ic-neg-contract-" + run);
["neg_offer_id", "neg_negotiation_id", "neg_agreement_id", "neg_transfer_id", "neg_endpoint", "neg_token",
 "neg_retired_transfer_id", "neg_provider_agreement_id"].forEach(function (v) { bru.setVar(v, ""); });''',
        tests='test("submodel stored (2xx)", function () { expect(res.getStatus()).to.be.within(200, 299); });',
        docs="""
**Who:** Bob → his submodel server.

**What:** the data the contract of this folder is about. **Script:** fresh ids for this folder (asset, policies,
contract definition), so it does not depend on 01-Provide.
""")
request(NEG, 2, "Bob offers it as an asset", "POST", "{{provider_mgmt}}/assets", headers=API_KEY,
        body=f'''{{
  "@context": [ "https://w3id.org/edc/connector/management/v2" ],
  "@type": "Asset",
  "@id": "{{{{neg_asset_id}}}}",
  "properties": {{
    "description": "PartTypeInformation of {{{{neg_part_id}}}}",
    "http://purl.org/dc/terms/type": {{ "@id": "https://w3id.org/catenax/taxonomy#Submodel" }},
    "https://admin-shell.io/aas/3/0/HasSemantics/semanticId": {{ "@id": "{PTI}" }}
  }},
  "dataAddress": {{
    "@type": "DataAddress",
    "type": "HttpData",
    "baseUrl": "{{{{data_server_internal}}}}/{{{{neg_submodel_id}}}}",
    "proxyPath": "false",
    "proxyQueryParams": "false",
    "proxyMethod": "false",
    "proxyBody": "false"
  }}
}}''',
        tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
        docs="**Who:** Bob → his connector (`POST /v4/assets`). **What:** the submodel asset, as in 01-Provide/03.")
request(NEG, 3, "Bob creates the access policy (Alice only)", "POST", "{{provider_mgmt}}/policydefinitions",
        headers=API_KEY,
        body=policy("neg_access_policy_id", "access", [MEMBERSHIP, FRAMEWORK,
                    '{ "leftOperand": "BusinessPartnerNumber", "operator": "isAnyOf", "rightOperand": ["{{consumer_bpn}}"] }']),
        tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
        docs="**What:** only Alice sees the offer.")
request(NEG, 4, "Bob creates the usage policy", "POST", "{{provider_mgmt}}/policydefinitions",
        headers=API_KEY, body=policy("neg_usage_policy_id", "use", [MEMBERSHIP, FRAMEWORK, purpose("cx.core.industrycore:1")]),
        tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
        docs="**What:** the contract Alice signs: usage purpose `cx.core.industrycore:1`.")
request(NEG, 5, "Bob publishes the offer", "POST", "{{provider_mgmt}}/contractdefinitions", headers=API_KEY,
        body=f'''{{
  "@context": [ {MGMT_CTX} ],
  "@type": "ContractDefinition",
  "@id": "{{{{neg_contract_id}}}}",
  "accessPolicyId": "{{{{neg_access_policy_id}}}}",
  "contractPolicyId": "{{{{neg_usage_policy_id}}}}",
  "assetsSelector": [
    {{ "@type": "Criterion", "operandLeft": "https://w3id.org/edc/v0.0.1/ns/id", "operator": "=", "operandRight": "{{{{neg_asset_id}}}}" }}
  ]
}}''',
        tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
        docs="**What:** asset + access policy + usage policy = the offer in Bob's catalog.")
request(NEG, 6, "Alice finds the offer in Bob's catalog", "POST", "{{consumer_mgmt}}/catalog/request", headers=API_KEY,
        body=catalog_body('{ "@type": "Criterion", "operandLeft": "https://w3id.org/edc/v0.0.1/ns/id", "operator": "=", "operandRight": "{{neg_asset_id}}" }'),
        before=need("neg_asset_id", "No offer of this folder yet: send 08/01 to 08/05 first."),
        tests='''const ds = [].concat(res.getBody().dataset || []);
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("exactly this folder's offer", function () { expect(ds.length).to.equal(1); });
test("it carries the Industry Core usage purpose", function () { expect(JSON.stringify(ds[0].hasPolicy)).to.contain("cx.core.industrycore:1"); });
bru.setVar("neg_offer_id", [].concat(ds[0].hasPolicy)[0]["@id"]);''',
        docs="""
**Who:** Alice → her connector (`POST /v4/catalog/request`) → Bob's connector over DSP.

**What:** the offer id Alice negotiates for (`neg_offer_id`).
""")
request(NEG, 7, "Alice starts the contract negotiation", "POST", "{{consumer_mgmt}}/contractnegotiations", headers=API_KEY,
        body=edr_request("neg_offer_id", "neg_asset_id", "cx.core.industrycore:1"),
        before=need("neg_offer_id", "No offer id yet: send 08/06 first."),
        tests='''test("started (200)", function () { expect(res.getStatus()).to.equal(200); });
test("an IdResponse with the negotiation id", function () { expect(res.getBody()["@id"]).to.be.a("string").and.not.empty; });
bru.setVar("neg_negotiation_id", res.getBody()["@id"]);''',
        docs="""
**Who:** Alice → her connector (`POST /v4/contractnegotiations`) → Bob's connector over DSP.

**What:** only the **contract negotiation**, no transfer: the same `ContractRequest` as 02-Consume/08 sends to
`/v4/edrs`. The answer is the negotiation id; the negotiation itself runs on in the background.
""")
request(NEG, 8, "Wait until the negotiation is FINALIZED", "GET",
        "{{consumer_mgmt}}/contractnegotiations/{{neg_negotiation_id}}/state", headers=API_KEY,
        before=need("neg_negotiation_id", "No negotiation yet: send 08/07 first."),
        after=poll_state("consumer_mgmt", "contractnegotiations", "neg_negotiation_id", ["FINALIZED"], "neg_negotiation_state"),
        tests='''test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("FINALIZED (after " + bru.getVar("neg_negotiation_state_attempts") + " request(s))", function () { expect(bru.getVar("neg_negotiation_state")).to.equal("FINALIZED"); });''',
        docs="""
**Who:** Alice → her connector (`GET /v4/contractnegotiations/{id}/state`).

**What:** the consumer side runs REQUESTING → REQUESTED → AGREED → VERIFIED → FINALIZED. Bob's connector checked
Alice's credentials (membership, framework agreement) and her BPN against the policies. The script asks again until
the state is final.
""")
request(NEG, 9, "Alice reads the negotiation", "GET", "{{consumer_mgmt}}/contractnegotiations/{{neg_negotiation_id}}",
        headers=API_KEY, before=need("neg_negotiation_id", "No negotiation yet: send 08/07 first."),
        tests='''const n = res.getBody() || {};
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("FINALIZED", function () { expect(n.state).to.equal("FINALIZED"); });
test("Alice is the CONSUMER", function () { expect(n.type).to.equal("CONSUMER"); });
test("counter party is Bob's DSP endpoint", function () { expect(n.counterPartyAddress).to.equal(bru.getEnvVar("provider_dsp")); });
test("it names the agreement", function () { expect(n.contractAgreementId).to.be.a("string").and.not.empty; });
bru.setVar("neg_agreement_id", n.contractAgreementId);''',
        docs="**Who:** Alice → her connector (`GET /v4/contractnegotiations/{id}`). **What:** the whole negotiation: type, counter party, protocol, agreement id.")
request(NEG, 10, "Alice reads the agreement of the negotiation", "GET",
        "{{consumer_mgmt}}/contractnegotiations/{{neg_negotiation_id}}/agreement", headers=API_KEY,
        before=need("neg_negotiation_id", "No negotiation yet: send 08/07 first."),
        tests='''const a = res.getBody() || {};
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("the agreement of 08/09", function () { expect(a["@id"]).to.equal(bru.getVar("neg_agreement_id")); });
test("for this folder's asset", function () { expect(a.assetId).to.equal(bru.getVar("neg_asset_id")); });
test("the usage purpose Alice asked for", function () { expect(JSON.stringify(a.policy)).to.contain("cx.core.industrycore:1"); });''',
        docs="""
**Who:** Alice → her connector (`GET /v4/contractnegotiations/{id}/agreement`).

**What:** the signed contract: asset, the usage policy both sides agreed on, provider and consumer, signing date.
""")
request(NEG, 11, "Alice queries her negotiations", "POST", "{{consumer_mgmt}}/contractnegotiations/request", headers=API_KEY,
        body=by_id("id", "neg_negotiation_id"), before=need("neg_negotiation_id", "No negotiation yet: send 08/07 first."),
        tests='''const rows = [].concat(res.getBody() || []);
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("exactly this negotiation, FINALIZED", function () {
  expect(rows).to.have.length(1);
  expect(rows[0].state).to.equal("FINALIZED");
});''',
        docs="**Who:** Alice → her connector (`POST /v4/contractnegotiations/request`). **What:** the query API with a `QuerySpec`: here by id.")
request(NEG, 12, "Alice reads the agreement by id", "GET", "{{consumer_mgmt}}/contractagreements/{{neg_agreement_id}}",
        headers=API_KEY, before=need("neg_agreement_id", "No agreement yet: send 08/09 first."),
        tests='''const a = res.getBody() || {};
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("for this folder's asset", function () { expect(a.assetId).to.equal(bru.getVar("neg_asset_id")); });
test("signed (contractSigningDate)", function () { expect(a.contractSigningDate).to.be.above(0); });''',
        docs="**Who:** Alice → her connector (`GET /v4/contractagreements/{id}`).")
request(NEG, 13, "Alice finds the negotiation of the agreement", "GET",
        "{{consumer_mgmt}}/contractagreements/{{neg_agreement_id}}/negotiation", headers=API_KEY,
        before=need("neg_agreement_id", "No agreement yet: send 08/09 first."),
        tests='''test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("the negotiation of 08/07", function () { expect(res.getBody()["@id"]).to.equal(bru.getVar("neg_negotiation_id")); });''',
        docs="**Who:** Alice → her connector (`GET /v4/contractagreements/{id}/negotiation`). **What:** the way back from a contract to how it came about.")
request(NEG, 14, "Bob finds his copy of the agreement", "POST", "{{provider_mgmt}}/contractagreements/request", headers=API_KEY,
        body=by_id("assetId", "neg_asset_id"), before=need("neg_agreement_id", "No agreement yet: send 08/09 first."),
        tests='''const rows = [].concat(res.getBody() || []);
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("one agreement for this folder's asset", function () { expect(rows).to.have.length(1); });
test("Alice is the consumer", function () { expect(rows[0].consumerId).to.equal(bru.getEnvVar("consumer_did")); });
test("Bob is the provider", function () { expect(rows[0].providerId).to.equal(bru.getEnvVar("provider_did")); });
test("the same usage purpose", function () { expect(JSON.stringify(rows[0].policy)).to.contain("cx.core.industrycore:1"); });
if (rows.length === 1) { bru.setVar("neg_provider_agreement_id", rows[0]["@id"]); }''',
        docs="""
**Who:** Bob → his connector (`POST /v4/contractagreements/request`, by asset id).

**What:** Bob's record of the same contract: Alice's DID as consumer, the same policy.

**Look at:** on EDC 1.0.0-RC8 each side stores the agreement under **its own id**: Bob's `@id` is not the id Alice
got in 08/09. Bob's id is kept as `neg_provider_agreement_id`; retire and reinstate (08/22, 08/24) need it.
""")
request(NEG, 15, "Alice starts the transfer", "POST", "{{consumer_mgmt}}/transferprocesses", headers=API_KEY,
        body=transfer_body("neg_agreement_id"), before=need("neg_agreement_id", "No agreement yet: send 08/09 first."),
        tests='''test("started (200)", function () { expect(res.getStatus()).to.equal(200); });
bru.setVar("neg_transfer_id", res.getBody()["@id"]);''',
        docs="""
**Who:** Alice → her connector (`POST /v4/transferprocesses`) → Bob's connector over DSP.

**What:** a **pull** transfer (`HttpData-PULL`) under the agreement. Bob's data plane (siglet) issues a token; Alice's
connector keeps it as an EDR.
""")
request(NEG, 16, "Wait until the transfer is STARTED", "GET", "{{consumer_mgmt}}/transferprocesses/{{neg_transfer_id}}/state",
        headers=API_KEY, before=need("neg_transfer_id", "No transfer yet: send 08/15 first."),
        after=poll_state("consumer_mgmt", "transferprocesses", "neg_transfer_id", ["STARTED"], "neg_transfer_state"),
        tests='''test("STARTED (after " + bru.getVar("neg_transfer_state_attempts") + " request(s))", function () { expect(bru.getVar("neg_transfer_state")).to.equal("STARTED"); });''',
        docs="**Who:** Alice → her connector (`GET /v4/transferprocesses/{id}/state`). **What:** REQUESTED → STARTED once Bob's data plane accepted it.")
request(NEG, 17, "Alice reads the transfer", "GET", "{{consumer_mgmt}}/transferprocesses/{{neg_transfer_id}}", headers=API_KEY,
        before=need("neg_transfer_id", "No transfer yet: send 08/15 first."),
        tests='''const t = res.getBody() || {};
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("Alice is the CONSUMER", function () { expect(t.type).to.equal("CONSUMER"); });
test("under the agreement of 08/09", function () { expect(t.contractId).to.equal(bru.getVar("neg_agreement_id")); });
test("HttpData-PULL", function () { expect(t.transferType).to.equal("HttpData-PULL"); });''',
        docs="**Who:** Alice → her connector (`GET /v4/transferprocesses/{id}`).")
request(NEG, 18, "Alice gets the address and token", "GET", "{{consumer_mgmt}}/edrs/{{neg_transfer_id}}/dataaddress", headers=API_KEY,
        before=need("neg_transfer_id", "No transfer yet: send 08/15 first."),
        tests='''const b = res.getBody() || {};
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("endpoint is Bob's data plane", function () { expect(b.endpoint).to.contain(bru.getEnvVar("dataplane_internal")); });
test("token present", function () { expect(b.authorization).to.be.a("string").and.not.empty; });
if (b.endpoint && b.authorization) {
  bru.setVar("neg_endpoint", b.endpoint.replace(bru.getEnvVar("dataplane_internal"), bru.getEnvVar("dataplane_public")));
  bru.setVar("neg_token", b.authorization);
}''',
        docs="""
**Who:** Alice → her connector (`GET /v4/edrs/{transfer}/dataaddress`).

**What:** a transfer started by hand gives the same EDR as the EDR negotiation of 02-Consume.
""")
request(NEG, 19, "Alice fetches the data", "GET", "{{neg_endpoint}}", headers=[("Authorization", "{{neg_token}}")],
        before=need("neg_token", "No token yet: send 08/18 first."),
        tests='''const b = res.getBody() || {};
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("the PartTypeInformation of this folder", function () { expect(b.partTypeInformation.manufacturerPartId).to.equal(bru.getVar("neg_part_id")); });''',
        docs="**Who:** Alice → Bob's data plane, with the token. **What:** the submodel Bob stored in 08/01.")
for seq, (verb, kind, wanted, what) in enumerate([("terminate", "TerminateTransfer", "TERMINATED", "terminates")], 20):
    request(NEG, seq, f"Alice {what} the transfer", "POST", "{{consumer_mgmt}}/transferprocesses/{{neg_transfer_id}}/" + verb,
            headers=API_KEY, body=reason(kind, f"Bruno: {verb} by hand") if kind else None,
            before=need("neg_transfer_id", "No transfer yet: send 08/15 first."),
            after=poll_state("consumer_mgmt", "transferprocesses", "neg_transfer_id", [wanted], "neg_transfer_state").replace(
                "let state = (res.getBody() || {}).state;", "let state = null;"),
            tests=f'''test("accepted (204)", function () {{ expect(res.getStatus()).to.equal(204); }});
test("{wanted} (after " + bru.getVar("neg_transfer_state_attempts") + " request(s))", function () {{ expect(bru.getVar("neg_transfer_state")).to.equal("{wanted}"); }});''',
            docs=f"""
**Who:** Alice → her connector (`POST /v4/transferprocesses/{{id}}/{verb}`) → Bob's connector.

**What:** Alice {what} the transfer; both connectors and Bob's data plane follow. The script waits for `{wanted}`.
""")
request(NEG, 21, "Alice queries her transfers", "POST", "{{consumer_mgmt}}/transferprocesses/request", headers=API_KEY,
        body=by_id("id", "neg_transfer_id"), before=need("neg_transfer_id", "No transfer yet: send 08/15 first."),
        tests='''const rows = [].concat(res.getBody() || []);
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("exactly this transfer, TERMINATED", function () {
  expect(rows).to.have.length(1);
  expect(rows[0].state).to.equal("TERMINATED");
});''',
        docs="**Who:** Alice → her connector (`POST /v4/transferprocesses/request`).")
request(NEG, 22, "Bob retires the agreement", "POST", "{{provider_mgmt}}/contractagreements/{{neg_provider_agreement_id}}/retire",
        headers=API_KEY, body='{ "@context": { "@vocab": "https://w3id.org/edc/v0.0.1/ns/" }, "reason": "Bruno: retired by hand" }',
        before=need("neg_provider_agreement_id", "No agreement of Bob yet: send 08/14 first."),
        tests='test("retired (204)", function () { expect(res.getStatus()).to.equal(204); });',
        docs="""
**Who:** Bob → his connector (`POST /v4/contractagreements/{id}/retire`).

**What:** the provider ends a contract before its time. The agreement stays on record, but no new transfer may use it.

**Look at:** the body names `reason` in the EDC vocabulary (`@vocab`): the management context does not define it.
""")
request(NEG, 23, "Alice cannot transfer under the retired agreement", "POST", "{{consumer_mgmt}}/transferprocesses",
        headers=API_KEY, body=transfer_body("neg_agreement_id"),
        before=need("neg_agreement_id", "No agreement yet: send 08/09 first."),
        after='bru.setVar("neg_retired_transfer_id", (res.getBody() || {})["@id"] || "");\n' + poll_state(
            "consumer_mgmt", "transferprocesses", "neg_retired_transfer_id", ["STARTED"], "neg_retired_state").replace(
            "let state = (res.getBody() || {}).state;", "let state = null;"),
        tests='''test("request accepted (200)", function () { expect(res.getStatus()).to.equal(200); });
test("Bob refuses it: TERMINATED, not STARTED", function () { expect(bru.getVar("neg_retired_state")).to.equal("TERMINATED"); });''',
        docs="""
**Who:** Alice → her connector → Bob's connector.

**What:** Alice's connector accepts the request, Bob's connector refuses the transfer: the agreement is retired.
""")
request(NEG, 24, "Bob reinstates the agreement", "POST", "{{provider_mgmt}}/contractagreements/{{neg_provider_agreement_id}}/unretire",
        headers=API_KEY, before=need("neg_provider_agreement_id", "No agreement of Bob yet: send 08/14 first."),
        tests='test("reinstated (204)", function () { expect(res.getStatus()).to.equal(204); });',
        docs="**Who:** Bob → his connector (`POST /v4/contractagreements/{id}/unretire`). **What:** the agreement is valid again.")
for seq, (kind, var, what) in enumerate([("contractdefinitions", "neg_contract_id", "offer"),
                                          ("policydefinitions", "neg_usage_policy_id", "usage policy"),
                                          ("policydefinitions", "neg_access_policy_id", "access policy")], 25):
    request(NEG, seq, f"Bob withdraws the {what}", "DELETE", "{{provider_mgmt}}/" + kind + "/{{" + var + "}}", headers=API_KEY,
            tests='test("deleted (204)", function () { expect(res.getStatus()).to.equal(204); });',
            docs=f"**What:** withdraws this folder's {what}.")
request(NEG, 28, "Bob tries to delete the asset", "DELETE", "{{provider_mgmt}}/assets/{{neg_asset_id}}", headers=API_KEY,
        tests='test("kept (409): the agreement references it", function () { expect(res.getStatus()).to.equal(409); });',
        docs="**What:** the asset is referenced by the agreement of 08/09, so Bob's connector keeps it (409).")


# ---------------------------------------------------------------------------------------------------------------- 09
REG = "09-Registry-API"
DTR_H = [("Edc-Bpn", "{{provider_bpn}}")]
folder(REG, 10, """
# 09 · Registry API: the rest of the AAS Registry API (SSP-001, SSP-002)

01 to 07 use the registry the way the Industry Core needs it: create a twin, add a submodel descriptor, look a twin
up by id, read it, delete it. This folder calls **the other operations** of the Digital Twin Registry on a twin of its
own, directly as Bob (`Edc-Bpn` = Bob, the owning tenant):

```
GET  /description                                    profiles the registry implements
POST /shell-descriptors           ─ PUT ─ GET         create, replace, read the twin
POST/GET/PUT/DELETE  …/submodel-descriptors[/{id}]    one submodel descriptor
GET/POST/DELETE      /lookup/shells/{id}              the twin's asset links (specificAssetIds)
POST /lookup/shellsByAssetLink                        find twins by asset links, also as another BPN
POST /submodel-descriptor/authorized                  may a data plane URL be served?
DELETE /shell-descriptors/{id}    ─ GET 404
```
""")
SM_BODY = f'''{{
  "id": "{{{{reg_submodel_id}}}}",
  "idShort": "%s",
  "semanticId": {{ "type": "ExternalReference", "keys": [ {{ "type": "GlobalReference", "value": "{PTI}" }} ] }},
  "endpoints": [
    {{
      "interface": "SUBMODEL-3.0",
      "protocolInformation": {{
        "href": "{{{{dataplane_internal}}}}/provider/{{{{reg_submodel_id}}}}/submodel",
        "endpointProtocol": "HTTP",
        "endpointProtocolVersion": [ "1.1" ],
        "subprotocol": "DSP",
        "subprotocolBody": "id=ic-reg-{{{{reg_run_id}}}};dspEndpoint={{{{provider_dsp}}}}",
        "subprotocolBodyEncoding": "plain",
        "securityAttributes": [ {{ "type": "NONE", "key": "NONE", "value": "NONE" }} ]
      }}
    }}
  ]
}}'''
TWIN_BODY = '''{
  "id": "{{reg_twin_id}}",
  "idShort": "%s",
  "globalAssetId": "{{reg_twin_id}}",
  "specificAssetIds": [
    { "name": "manufacturerId", "value": "{{provider_bpn}}",
      "externalSubjectId": { "type": "ExternalReference", "keys": [ { "type": "GlobalReference", "value": "PUBLIC_READABLE" } ] } },
    { "name": "manufacturerPartId", "value": "{{reg_part_id}}",
      "externalSubjectId": { "type": "ExternalReference", "keys": [ { "type": "GlobalReference", "value": "{{consumer_bpn}}" } ] } },
    { "name": "digitalTwinType", "value": "PartType",
      "externalSubjectId": { "type": "ExternalReference", "keys": [ { "type": "GlobalReference", "value": "PUBLIC_READABLE" } ] } }
  ]
}'''
request(REG, 1, "The registry describes itself", "GET", "{{dtr_api}}/description", headers=DTR_H,
        before='''// Fresh ids for this folder, so it runs on its own and again and again.
const run = Date.now().toString(36);
const hex = function (n) { let s = ""; while (s.length < n) s += Math.floor(Math.random() * 16).toString(16); return s; };
const uuid = function () { return hex(8) + "-" + hex(4) + "-4" + hex(3) + "-a" + hex(3) + "-" + hex(12); };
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
const twin = "urn:uuid:" + uuid(), sm = "urn:uuid:" + uuid();
bru.setVar("reg_run_id", run);
bru.setVar("reg_twin_id", twin);
bru.setVar("reg_twin_id_b64", b64url(twin));
bru.setVar("reg_submodel_id", sm);
bru.setVar("reg_submodel_id_b64", b64url(sm));
bru.setVar("reg_part_id", "IC-REG-" + run.toUpperCase());
bru.setVar("reg_serial", "SN-REG-" + run.toUpperCase());''',
        tests='''const p = (res.getBody() || {}).profiles || [];
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("an AAS Registry (SSP-001)", function () { expect(p.join(" ")).to.contain("AssetAdministrationShellRegistryServiceSpecification/SSP-001"); });
test("a Discovery service (SSP-001)", function () { expect(p.join(" ")).to.contain("DiscoveryServiceSpecification/SSP-001"); });''',
        docs="""
**Who:** Bob → his Digital Twin Registry, directly (`GET /api/v3/description`).

**What:** the AAS service profiles the registry implements. **Script:** fresh ids for this folder's twin.
""")
request(REG, 2, "Bob registers a twin", "POST", "{{dtr_api}}/shell-descriptors", headers=DTR_H,
        body=TWIN_BODY % "registry-api-{{reg_run_id}}",
        before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        tests='test("registered (201)", function () { expect(res.getStatus()).to.equal(201); });',
        docs="**What:** a part type twin without submodels; this folder adds and changes them below.")
request(REG, 3, "Bob replaces the twin", "PUT", "{{dtr_api}}/shell-descriptors/{{reg_twin_id_b64}}", headers=DTR_H,
        body=TWIN_BODY % "registry-api-{{reg_run_id}}-renamed",
        before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        tests='test("replaced (204)", function () { expect(res.getStatus()).to.equal(204); });',
        docs="""
**Who:** Bob → his registry (`PUT /shell-descriptors/{base64url id}`).

**What:** PUT replaces the **whole** descriptor: here with a new `idShort`.
""")
request(REG, 4, "Bob reads the replaced twin", "GET", "{{dtr_api}}/shell-descriptors/{{reg_twin_id_b64}}", headers=DTR_H,
        before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        tests='''test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("the new idShort", function () { expect(res.getBody().idShort).to.equal("registry-api-" + bru.getVar("reg_run_id") + "-renamed"); });''',
        docs="**What:** the change of 09/03 is there.")
request(REG, 5, "Bob adds a submodel descriptor", "POST", "{{dtr_api}}/shell-descriptors/{{reg_twin_id_b64}}/submodel-descriptors",
        headers=DTR_H, body=SM_BODY % "PartTypeInformation", before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        tests='test("added (201)", function () { expect(res.getStatus()).to.equal(201); });',
        docs="**Who:** Bob → his registry (`POST …/submodel-descriptors`).")
request(REG, 6, "Bob lists the twin's submodel descriptors", "GET",
        "{{dtr_api}}/shell-descriptors/{{reg_twin_id_b64}}/submodel-descriptors", headers=DTR_H,
        before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        tests='''const r = (res.getBody() || {}).result || [];
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("one descriptor: this folder's submodel", function () {
  expect(r).to.have.length(1);
  expect(r[0].id).to.equal(bru.getVar("reg_submodel_id"));
});''',
        docs="**Who:** Bob → his registry (`GET /shell-descriptors/{id}/submodel-descriptors`). **What:** a page of descriptors (`result`, `paging_metadata`).")
request(REG, 7, "Bob replaces the submodel descriptor", "PUT",
        "{{dtr_api}}/shell-descriptors/{{reg_twin_id_b64}}/submodel-descriptors/{{reg_submodel_id_b64}}", headers=DTR_H,
        body=SM_BODY % "PartTypeInformation-v2", before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        tests='test("replaced (204)", function () { expect(res.getStatus()).to.equal(204); });',
        docs="**Who:** Bob → his registry (`PUT …/submodel-descriptors/{base64url id}`).")
request(REG, 8, "Bob reads the submodel descriptor", "GET",
        "{{dtr_api}}/shell-descriptors/{{reg_twin_id_b64}}/submodel-descriptors/{{reg_submodel_id_b64}}", headers=DTR_H,
        before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        tests=f'''const d = res.getBody() || {{}};
test("status 200", function () {{ expect(res.getStatus()).to.equal(200); }});
test("the new idShort", function () {{ expect(d.idShort).to.equal("PartTypeInformation-v2"); }});
test("the PartTypeInformation semantic id", function () {{ expect(JSON.stringify(d.semanticId)).to.contain("{PTI}"); }});''',
        docs="**Who:** Bob → his registry (`GET …/submodel-descriptors/{base64url id}`).")
request(REG, 9, "Bob reads the twin's asset links", "GET", "{{dtr_api}}/lookup/shells/{{reg_twin_id_b64}}", headers=DTR_H,
        before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        tests='''const names = [].concat(res.getBody() || []).map(function (s) { return s.name; });
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("the three specificAssetIds of 09/02", function () { expect(names).to.have.members(["manufacturerId", "manufacturerPartId", "digitalTwinType"]); });''',
        docs="""
**Who:** Bob → his registry (`GET /lookup/shells/{base64url id}`, Discovery SSP-001).

**What:** the twin's **asset links**: the `specificAssetIds` partners search by.
""")
request(REG, 10, "Bob adds a serial number link", "POST", "{{dtr_api}}/lookup/shells/{{reg_twin_id_b64}}", headers=DTR_H,
        body='''[
  { "name": "partInstanceId", "value": "{{reg_serial}}",
    "externalSubjectId": { "type": "ExternalReference", "keys": [ { "type": "GlobalReference", "value": "{{consumer_bpn}}" } ] } }
]''',
        before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        after='''const r = await bru.sendRequest({
  method: "GET",
  url: bru.getEnvVar("dtr_api") + "/lookup/shells/" + bru.getVar("reg_twin_id_b64"),
  headers: { "Edc-Bpn": bru.getEnvVar("provider_bpn") }
});
bru.setVar("reg_links_after_post", JSON.stringify((r && r.data) || []));''',
        tests='''test("added (201)", function () { expect(res.getStatus()).to.equal(201); });
test("added to the others, not replacing them (4 links now)", function () { expect(JSON.parse(bru.getVar("reg_links_after_post"))).to.have.length(4); });''',
        docs="""
**Who:** Bob → his registry (`POST /lookup/shells/{base64url id}`).

**What:** adds asset links to a twin. On this registry (0.12.0) POST **adds**; the three links of 09/02 stay.
""")
request(REG, 11, "Bob finds the twin by its asset links", "POST", "{{dtr_api}}/lookup/shellsByAssetLink", headers=DTR_H,
        body='''[
  { "name": "manufacturerPartId", "value": "{{reg_part_id}}" },
  { "name": "partInstanceId", "value": "{{reg_serial}}" }
]''',
        before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        tests='''test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("exactly this folder's twin", function () { expect(res.getBody().result).to.eql([bru.getVar("reg_twin_id")]); });''',
        docs="""
**Who:** Bob → his registry (`POST /lookup/shellsByAssetLink`).

**What:** the POST form of the lookup of 02-Consume/05: several links in the body, all must match.
""")
request(REG, 12, "Charlie finds nothing by the same links", "POST", "{{dtr_api}}/lookup/shellsByAssetLink",
        headers=[("Edc-Bpn", "{{partner_bpn}}")],
        body='''[
  { "name": "manufacturerPartId", "value": "{{reg_part_id}}" }
]''',
        before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        tests='''test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("no twin: the part number is shared with Alice only", function () { expect(res.getBody().result).to.eql([]); });''',
        docs="""
**Who:** the registry asked with Charlie's BPN in `Edc-Bpn`.

**What:** `manufacturerPartId` is shared with Alice only, so the lookup finds nothing for Charlie. In the dataspace
the header comes from Bob's data plane (04-Partner); here it is set directly, as the data plane would.
""")
request(REG, 13, "The data plane may serve the submodel URL", "POST", "{{dtr_api}}/submodel-descriptor/authorized",
        headers=[("Edc-Bpn", "{{consumer_bpn}}")],
        body='''{ "submodelEndpointUrl": "{{dataplane_internal}}/provider/{{reg_submodel_id}}/submodel" }''',
        before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        after='''const r = await bru.sendRequest({
  method: "POST",
  url: bru.getEnvVar("dtr_api") + "/submodel-descriptor/authorized",
  headers: { "Edc-Bpn": bru.getEnvVar("consumer_bpn"), "Content-Type": "application/json" },
  data: { submodelEndpointUrl: bru.getEnvVar("dataplane_internal") + "/provider/urn:uuid:not-registered/submodel" }
}).catch(function (e) { return { status: e.status || (e.response && e.response.status) }; });
bru.setVar("reg_unknown_url_status", r && r.status);''',
        tests='''test("a registered submodel URL: 200", function () { expect(res.getStatus()).to.equal(200); });
test("an unregistered URL: 403", function () { expect(Number(bru.getVar("reg_unknown_url_status"))).to.equal(403); });''',
        docs="""
**Who:** a data plane → the registry (`POST /submodel-descriptor/authorized`).

**What:** the check a data plane can make before it serves a submodel: is this URL a registered submodel endpoint?
An unknown URL is refused (403). With granular access control on, the registry would also check the BPN; this
stack's registry runs without it.
""")
request(REG, 14, "Bob removes the twin's asset links", "DELETE", "{{dtr_api}}/lookup/shells/{{reg_twin_id_b64}}", headers=DTR_H,
        before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        after='''const r = await bru.sendRequest({
  method: "GET",
  url: bru.getEnvVar("dtr_api") + "/lookup/shells/" + bru.getVar("reg_twin_id_b64"),
  headers: { "Edc-Bpn": bru.getEnvVar("provider_bpn") }
});
bru.setVar("reg_links_after_delete", JSON.stringify((r && r.data) || null));''',
        tests='''test("removed (204)", function () { expect(res.getStatus()).to.equal(204); });
test("no asset links left", function () { expect(JSON.parse(bru.getVar("reg_links_after_delete"))).to.eql([]); });''',
        docs="""
**Who:** Bob → his registry (`DELETE /lookup/shells/{base64url id}`).

**What:** removes **all** asset links of the twin; nobody finds it by lookup any more, the twin itself stays.
""")
request(REG, 15, "Bob deletes the submodel descriptor", "DELETE",
        "{{dtr_api}}/shell-descriptors/{{reg_twin_id_b64}}/submodel-descriptors/{{reg_submodel_id_b64}}", headers=DTR_H,
        before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        tests='test("deleted (204)", function () { expect(res.getStatus()).to.equal(204); });',
        docs="**Who:** Bob → his registry (`DELETE …/submodel-descriptors/{base64url id}`).")
request(REG, 16, "Bob deletes the twin", "DELETE", "{{dtr_api}}/shell-descriptors/{{reg_twin_id_b64}}", headers=DTR_H,
        before=need("reg_twin_id", "No ids yet: send 09/01 first."),
        after='''const r = await bru.sendRequest({
  method: "GET",
  url: bru.getEnvVar("dtr_api") + "/shell-descriptors/" + bru.getVar("reg_twin_id_b64"),
  headers: { "Edc-Bpn": bru.getEnvVar("provider_bpn") }
}).catch(function (e) { return { status: e.status || (e.response && e.response.status) }; });
bru.setVar("reg_gone_status", r && r.status);''',
        tests='''test("deleted (204)", function () { expect(res.getStatus()).to.equal(204); });
test("gone: GET answers 404", function () { expect(Number(bru.getVar("reg_gone_status"))).to.equal(404); });''',
        docs="**Who:** Bob → his registry (`DELETE /shell-descriptors/{base64url id}`).")


# ---------------------------------------------------------------------------------------------------------------- 10
UIP = "10-Unique-ID-Push"
TAXO = "https://w3id.org/catenax/taxonomy#"
CX_VERSION = "https://w3id.org/catenax/ontology/common#version"
UIP_TYPE = {"parent": TAXO + "UniqueIdPushConnectToParentNotification", "child": TAXO + "UniqueIdPushConnectToChildNotification"}
UIP_PURPOSE = "cx.core.industrycore:1"
folder(UIP, 11, """
# 10 · Unique ID Push: notifications through the data plane (Industry Core KIT, API 2.1.0)

A supplier tells its customer the Catena-X id of a part it delivered (**connect-to-parent**), and a customer tells its
supplier which assembly a part went into (**connect-to-child**). The **receiver** offers an inbox as a connector asset
(`dct:type` = `cx-taxo:UniqueIdPushConnectToParentNotification` or `…ConnectToChildNotification`,
`cx-common:version` 2.1, usage purpose `cx.core.industrycore:1`); the **sender** negotiates for it and POSTs the
notification through the receiver's data plane. Here the roles of 01–07 turn round for the first part: Alice provides,
Bob consumes.

```
connect-to-parent    Bob (supplier) ── DSP: catalog, contract ──▶ Alice's connector
                     Bob ── POST + token ──▶ Alice's data plane ── Edc-Bpn: Bob ──▶ Alice's inbox (uniqueid-inbox)
connect-to-child     Alice (customer) ── the same, the other way ──▶ Bob's inbox
```

The inbox answers as the KIT's OpenAPI says: 201 (the data plane delivers it as 200), 400 malformed, 403 the header's
sender is not the one the data plane names, 409 the same messageId again, 422 not for this receiver.
The folder needs nothing else: 01 creates fresh ids. 27 requests.
""")
UIP_IDS = '''// Fresh ids for this folder, so it runs on its own and again and again.
const run = Date.now().toString(36);
const hex = function (n) { let s = ""; while (s.length < n) s += Math.floor(Math.random() * 16).toString(16); return s; };
const uuid = function () { return hex(8) + "-" + hex(4) + "-4" + hex(3) + "-a" + hex(3) + "-" + hex(12); };
bru.setVar("uip_run", run);
["parent", "child"].forEach(function (k) {
  bru.setVar("uip_" + k + "_asset_id", "uip-" + k + "-" + run);
  bru.setVar("uip_" + k + "_access_id", "uip-" + k + "-access-" + run);
  bru.setVar("uip_" + k + "_usage_id", "uip-" + k + "-usage-" + run);
  bru.setVar("uip_" + k + "_contract_id", "uip-" + k + "-contract-" + run);
  bru.setVar("uip_" + k + "_message_id", uuid());
  ["offer_id", "negotiation_id", "transfer_id", "agreement_id", "endpoint", "token", "edr_ready", "poll_attempt", "offered"]
    .forEach(function (v) { bru.setVar("uip_" + k + "_" + v, ""); });
});
bru.setVar("uip_item_id", "urn:uuid:" + uuid());       // Bob's serialized part, delivered to Alice (the child)
bru.setVar("uip_assembly_id", "urn:uuid:" + uuid());   // Alice's assembly it went into (the parent)
bru.setVar("uip_part_id", "IC-PART-" + run.toUpperCase());
bru.setVar("uip_customer_part_id", "CUST-" + run.toUpperCase());
bru.setVar("uip_serial", "SN-" + run.toUpperCase() + "-1");
bru.setVar("uip_sent", new Date().toISOString());'''


def uip_new_message(var):
    """Pre-request script line: a fresh messageId in <var>."""
    return ('const hex = function (n) { let s = ""; while (s.length < n) s += Math.floor(Math.random() * 16).toString(16); return s; };\n'
            f'bru.setVar("{var}", hex(8) + "-" + hex(4) + "-4" + hex(3) + "-a" + hex(3) + "-" + hex(12));')


def uip_parent_note(message="{{uip_parent_message_id}}", sender="{{provider_bpn}}", receiver="{{consumer_bpn}}",
                    context="IndustryCore-UniqueIDPush-ConnectToParent:2.1.0", items=True):
    listing = '''"listOfItems": [
      {
        "catenaXId": "{{uip_item_id}}",
        "manufacturerId": "{{provider_bpn}}",
        "manufacturerPartId": "{{uip_part_id}}",
        "customerPartId": "{{uip_customer_part_id}}",
        "partInstanceId": "{{uip_serial}}"
      }
    ]''' if items else '"information": "no listOfItems"'
    return f'''{{
  "header": {{
    "messageId": "{message}",
    "context": "{context}",
    "sentDateTime": "{{{{uip_sent}}}}",
    "senderBpn": "{sender}",
    "receiverBpn": "{receiver}",
    "version": "3.0.0"
  }},
  "content": {{
    "digitalTwinType": "PartInstance",
    {listing}
  }}
}}'''


def uip_asset(k, owner_bpn):
    return f'''{{
  "@context": [ "https://w3id.org/edc/connector/management/v2" ],
  "@type": "Asset",
  "@id": "{{{{uip_{k}_asset_id}}}}",
  "properties": {{
    "description": "Unique ID Push inbox ({'connect-to-parent' if k == 'parent' else 'connect-to-child'})",
    "http://purl.org/dc/terms/type": {{ "@id": "{UIP_TYPE[k]}" }},
    "{CX_VERSION}": "2.1"
  }},
  "dataAddress": {{
    "@type": "DataAddress",
    "type": "HttpData",
    "baseUrl": "{{{{uniqueid_inbox_internal}}}}/{{{{{owner_bpn}}}}}/uniqueidpush/connect-to-{k}",
    "proxyPath": "false",
    "proxyQueryParams": "false",
    "proxyMethod": "true",
    "proxyBody": "true"
  }}
}}'''


def uip_catalog_tests(k):
    return f'''const ds = [].concat(res.getBody().dataset || []);
const mine = ds.filter(function (d) {{ return (d["@id"] || d.id) === bru.getVar("uip_{k}_asset_id"); }});
test("status 200", function () {{ expect(res.getStatus()).to.equal(200); }});
test("every dataset found is a {k} inbox", function () {{
  ds.forEach(function (d) {{ expect(JSON.stringify(d)).to.contain("{UIP_TYPE[k].split('#')[1]}"); }});
}});
test("this run's inbox is offered", function () {{ expect(mine.length).to.equal(1); }});
test("cx-common:version is 2.1", function () {{ expect(mine[0]["{CX_VERSION}"]).to.equal("2.1"); }});
test("offer carries the Industry Core usage purpose", function () {{ expect(JSON.stringify(mine[0].hasPolicy)).to.contain("{UIP_PURPOSE}"); }});
bru.setVar("uip_{k}_offer_id", [].concat(mine[0].hasPolicy)[0]["@id"]);'''


def uip_address_tests(k, side):
    return f'''const b = res.getBody() || {{}};
test("status 200", function () {{ expect(res.getStatus()).to.equal(200); }});
test("endpoint is the receiver's data plane ({side})", function () {{ expect(b.endpoint).to.equal(bru.getEnvVar("dataplane_internal") + "/{side}"); }});
test("token present", function () {{ expect(b.authorization).to.be.a("string").and.not.empty; }});
if (b.endpoint && b.authorization) {{
  bru.setVar("uip_{k}_endpoint", b.endpoint.replace(bru.getEnvVar("dataplane_internal"), bru.getEnvVar("dataplane_public")));
  bru.setVar("uip_{k}_token", b.authorization);
}}'''


def uip_received(k, mgmt):
    """After-response script: which agreement the notification came with, from the receiver's connector."""
    return f'''const e = res.getBody() || {{}};
bru.setVar("uip_{k}_agreement_asset", "");
if (e.agreementId) {{
  const r = await bru.sendRequest({{
    method: "GET",
    url: bru.getEnvVar("{mgmt}") + "/contractagreements/" + e.agreementId,
    headers: {{ "X-Api-Key": bru.getEnvVar("connector_api_key") }}
  }}).catch(function (err) {{ return {{ data: {{}} }}; }});
  bru.setVar("uip_{k}_agreement_asset", (r && r.data && r.data.assetId) || "");
}}'''


request(UIP, 1, "Alice offers her connect-to-parent inbox as an asset", "POST", "{{consumer_mgmt}}/assets", headers=API_KEY,
        body=uip_asset("parent", "consumer_bpn"), before=UIP_IDS,
        tests='''test("created (200)", function () { expect(res.getStatus()).to.equal(200); });
test("id matches uip_parent_asset_id", function () { expect(res.getBody()["@id"]).to.equal(bru.getVar("uip_parent_asset_id")); });''',
        docs="""
**Who:** Alice (the customer, the **receiver** of connect-to-parent) → her connector (`POST /v4/assets`).

**What:** the inbox as an asset, with the properties the KIT prescribes: `dct:type` =
`cx-taxo:UniqueIdPushConnectToParentNotification` and `cx-common:version` = `2.1`. The data address is Alice's backend
(`uniqueid-inbox`, path `/<Alice's BPN>/uniqueidpush/connect-to-parent`); `proxyMethod` and `proxyBody` are on, so the
sender's POST and its body reach it.

**Script:** fresh ids for the whole folder.
""")
request(UIP, 2, "Alice's access policy (her supplier Bob only)", "POST", "{{consumer_mgmt}}/policydefinitions", headers=API_KEY,
        body=policy("uip_parent_access_id", "access", [MEMBERSHIP, FRAMEWORK,
                    '{ "leftOperand": "BusinessPartnerNumber", "operator": "isAnyOf", "rightOperand": ["{{provider_bpn}}"] }']),
        before=need("uip_parent_access_id", "No ids yet: send 10/01 first."),
        tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
        docs="""
**What:** who may see Alice's inbox: Catena-X members under the framework agreement, and of them only her supplier
Bob. The KIT leaves the access policy to the receiver (all suppliers, or BPN-based).
""")
request(UIP, 3, "Alice's usage policy (Industry Core purpose)", "POST", "{{consumer_mgmt}}/policydefinitions", headers=API_KEY,
        body=policy("uip_parent_usage_id", "use", [MEMBERSHIP, FRAMEWORK, purpose(UIP_PURPOSE)]),
        before=need("uip_parent_usage_id", "No ids yet: send 10/01 first."),
        tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
        docs="""
**What:** the KIT protects Unique ID Push endpoints with the purpose `cx.core.industrycore:1`. Here the usage policy
says what the **receiver** does with the notifications; the sender checks it when it negotiates.
""")
request(UIP, 4, "Alice offers the inbox", "POST", "{{consumer_mgmt}}/contractdefinitions", headers=API_KEY,
        body='''{
  "@context": [ "https://w3id.org/edc/connector/management/v2" ],
  "@type": "ContractDefinition",
  "@id": "{{uip_parent_contract_id}}",
  "accessPolicyId": "{{uip_parent_access_id}}",
  "contractPolicyId": "{{uip_parent_usage_id}}",
  "assetsSelector": [
    { "@type": "Criterion", "operandLeft": "https://w3id.org/edc/v0.0.1/ns/id", "operator": "=", "operandRight": "{{uip_parent_asset_id}}" }
  ]
}''',
        before=need("uip_parent_contract_id", "No ids yet: send 10/01 first."),
        tests='test("created (200)", function () { expect(res.getStatus()).to.equal(200); });',
        docs="**What:** asset + access policy + usage policy = the inbox offer in Alice's catalog.")
request(UIP, 5, "Bob finds Alice's inbox in her catalog by type", "POST", "{{provider_mgmt}}/catalog/request", headers=API_KEY,
        body=catalog_body('{ "@type": "Criterion", "operandLeft": "\'http://purl.org/dc/terms/type\'.\'@id\'", "operator": "=", "operandRight": "%s" }' % UIP_TYPE["parent"],
                          dsp="{{consumer_dsp}}", counterparty="{{consumer_did}}"),
        before=need("uip_parent_asset_id", "No ids yet: send 10/01 first."),
        tests=uip_catalog_tests("parent"),
        docs="""
**Who:** Bob (the supplier, the **sender**) → his connector (`POST /v4/catalog/request`) → Alice's connector over DSP.

**What:** Bob does not know Alice's asset id; he filters her catalog by `dct:type`, the way the KIT makes notification
inboxes discoverable. The offer's `cx-common:version` tells him which API version Alice accepts.
""")
request(UIP, 6, "Bob checks the usage purpose and signs (EDR)", "POST", "{{provider_mgmt}}/edrs", headers=API_KEY,
        body=edr_request("uip_parent_offer_id", "uip_parent_asset_id", UIP_PURPOSE, dsp="{{consumer_dsp}}", assigner="{{consumer_did}}"),
        before=need("uip_parent_offer_id", "No inbox offer yet: send 10/05 first."),
        tests='''test("negotiation started (200)", function () { expect(res.getStatus()).to.equal(200); });
bru.setVar("uip_parent_negotiation_id", res.getBody()["@id"]);
bru.setVar("uip_parent_transfer_id", "");''',
        docs="""
**Who:** Bob → his connector (`POST /v4/edrs`) → Alice's connector.

**What:** contract negotiation and transfer in one go, the roles turned round: **Alice's** connector checks **Bob's**
credentials, and Bob's connector keeps the EDR for Alice's inbox.
""")
request(UIP, 7, "Wait for the EDR of Alice's inbox", "POST", "{{provider_mgmt}}/edrs/request", headers=API_KEY,
        body=edr_query("uip_parent"),
        before=need("uip_parent_negotiation_id", "No negotiation yet: send 10/06 first.") + '\nbru.setVar("uip_parent_transfer_id", "");',
        after=wait_edr("uip_parent", mgmt="provider_mgmt"),
        tests='''test("EDR ready (after " + bru.getVar("uip_parent_poll_attempt") + " request(s))", function () { expect(bru.getVar("uip_parent_edr_ready")).to.equal("yes"); });
test("contract agreed", function () { expect(bru.getVar("uip_parent_agreement_id")).to.be.a("string").and.not.empty; });''',
        docs="**What:** waits until the contract is agreed and Bob holds the EDR; one Send is enough.")
request(UIP, 8, "Get the address and token of Alice's inbox", "GET",
        "{{provider_mgmt}}/edrs/{{uip_parent_transfer_id}}/dataaddress?auto_refresh=true", headers=API_KEY,
        before=need("uip_parent_transfer_id", "No EDR yet: send 10/06 and 10/07 first."),
        tests=uip_address_tests("parent", "consumer"),
        docs="""
**Who:** Bob → his connector (`GET /v4/edrs/{transfer}/dataaddress`).

**What:** the endpoint of **Alice's** data plane and a token her siglet issued for this contract.
""")
request(UIP, 9, "Bob pushes the Unique ID (connect-to-parent)", "POST", "{{uip_parent_endpoint}}",
        headers=[("Authorization", "{{uip_parent_token}}")], body=uip_parent_note(),
        before=need("uip_parent_token", "No token yet: send 10/08 first."),
        tests='''test("accepted: 201 from the inbox, delivered as 200 by the data plane", function () { expect(res.getStatus()).to.equal(200); });
test("the inbox confirms this messageId", function () { expect(res.getBody().received).to.equal(bru.getVar("uip_parent_message_id")); });''',
        docs="""
**Who:** Bob → **Alice's data plane** (token checked by her siglet) → Alice's inbox.

**What:** the connect-to-parent notification: header (Message Header 3.0.0, `context`
`IndustryCore-UniqueIDPush-ConnectToParent:2.1.0`) and one serialized part Bob delivered: its Catena-X id, his BPN and
part number, Alice's part number for it, the serial number. Alice can now use the twin id without looking it up in Bob's
registry.
""")
request(UIP, 10, "Alice's backend has it, from Bob", "GET",
        "{{uniqueid_inbox}}/{{consumer_bpn}}/uniqueidpush/received?messageId={{uip_parent_message_id}}",
        before=need("uip_parent_message_id", "No ids yet: send 10/01 first."),
        after=uip_received("parent", "consumer_mgmt"),
        tests='''const e = res.getBody() || {};
const item = (((e.notification || {}).content || {}).listOfItems || [])[0] || {};
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("a connect-to-parent notification", function () { expect(e.kind).to.equal("connect-to-parent"); });
test("Edc-Bpn is Bob: set by Alice's data plane from the contract", function () { expect(e.edcBpn).to.equal(bru.getEnvVar("provider_bpn")); });
test("it came under Alice's agreement for this inbox", function () { expect(bru.getVar("uip_parent_agreement_asset")).to.equal(bru.getVar("uip_parent_asset_id")); });
test("the item arrived as sent", function () {
  expect(item.catenaXId).to.equal(bru.getVar("uip_item_id"));
  expect(item.partInstanceId).to.equal(bru.getVar("uip_serial"));
});''',
        docs="""
**Who:** Alice's application → her inbox backend (`GET /<BPN>/uniqueidpush/received`, `localhost:19083`), then her
connector (`GET /v4/contractagreements/{id}`).

**What:** what arrived, and from whom: the `Edc-Bpn` the data plane set (never the client) and the agreement the token
belonged to, which is Alice's agreement for this inbox.
""")
request(UIP, 11, "The same message twice is refused (409)", "POST", "{{uip_parent_endpoint}}",
        headers=[("Authorization", "{{uip_parent_token}}")], body=uip_parent_note(),
        before=need("uip_parent_token", "No token yet: send 10/08 first."),
        tests='test("409: this messageId was received already", function () { expect(res.getStatus()).to.equal(409); });',
        docs="**What:** a messageId must never be reused; the inbox refuses the same notification again (409).")
request(UIP, 12, "A forged sender is refused (403)", "POST", "{{uip_parent_endpoint}}",
        headers=[("Authorization", "{{uip_parent_token}}")],
        body=uip_parent_note(message="{{uip_forged_message_id}}", sender="{{partner_bpn}}"),
        before=need("uip_parent_token", "No token yet: send 10/08 first.") + "\n" + uip_new_message("uip_forged_message_id"),
        tests='test("403: the header names Charlie, the data plane names Bob", function () { expect(res.getStatus()).to.equal(403); });',
        docs="""
**What:** Bob writes Charlie's BPN into `header.senderBpn`. Alice's data plane sets `Edc-Bpn` from the contract (Bob),
the inbox compares the two and refuses (403). The header alone proves nothing; the contract does.
""")
request(UIP, 13, "A notification for another receiver is refused (422)", "POST", "{{uip_parent_endpoint}}",
        headers=[("Authorization", "{{uip_parent_token}}")],
        body=uip_parent_note(message="{{uip_other_message_id}}", receiver="{{other_bpn}}"),
        before=need("uip_parent_token", "No token yet: send 10/08 first.") + "\n" + uip_new_message("uip_other_message_id"),
        tests='test("422: well formed, but not for Alice", function () { expect(res.getStatus()).to.equal(422); });',
        docs="**What:** `header.receiverBpn` names another company: syntactically fine, semantically not Alice's (422).")
request(UIP, 14, "A malformed notification is refused (400)", "POST", "{{uip_parent_endpoint}}",
        headers=[("Authorization", "{{uip_parent_token}}")],
        body=uip_parent_note(message="{{uip_bad_message_id}}", items=False),
        before=need("uip_parent_token", "No token yet: send 10/08 first.") + "\n" + uip_new_message("uip_bad_message_id"),
        tests='''test("400: content.listOfItems is required", function () { expect(res.getStatus()).to.equal(400); });
test("the inbox says what is missing", function () { expect(JSON.stringify(res.getBody())).to.contain("listOfItems"); });''',
        docs="**What:** `content.listOfItems` is required by the OpenAPI; without it the inbox answers 400, through the data plane.")
request(UIP, 15, "No token, no inbox (401)", "POST", "{{dataplane_public}}/consumer",
        body=uip_parent_note(message="{{uip_bad_message_id}}"),
        tests='test("401 without a token", function () { expect(res.getStatus()).to.equal(401); });',
        docs="**What:** Alice's data plane answers nobody without a token from a contract; the inbox is never reached.")
request(UIP, 16, "Charlie does not see Alice's inbox", "POST", "{{partner_mgmt}}/catalog/request", headers=API_KEY,
        body=catalog_body('{ "@type": "Criterion", "operandLeft": "https://w3id.org/edc/v0.0.1/ns/id", "operator": "=", "operandRight": "{{uip_parent_asset_id}}" }',
                          dsp="{{consumer_dsp}}", counterparty="{{consumer_did}}"),
        before=need("uip_parent_asset_id", "No ids yet: send 10/01 first."),
        tests='''test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("no dataset: the access policy names Bob only", function () { expect([].concat(res.getBody().dataset || [])).to.have.length(0); });''',
        docs="""
**Who:** Charlie → his connector → Alice's connector over DSP.

**What:** Charlie is not Alice's supplier; her access policy hides the inbox from him, so he cannot even negotiate.
""")
request(UIP, 17, "Bob cannot sign for another purpose", "POST", "{{provider_mgmt}}/edrs", headers=API_KEY,
        body=edr_request("uip_parent_offer_id", "uip_parent_asset_id", "cx.core.qualityNotification:1", dsp="{{consumer_dsp}}", assigner="{{consumer_did}}"),
        before=need("uip_parent_offer_id", "No inbox offer yet: send 10/05 first."),
        after='''// The negotiation starts (200) and fails at Alice's connector: wait for its final state.
const id = res.getBody()["@id"];
let state = "";
for (let i = 0; i < 20 && ["TERMINATED", "FINALIZED"].indexOf(state) < 0; i++) {
  await bru.sleep(1000);
  const r = await bru.sendRequest({
    method: "GET",
    url: bru.getEnvVar("provider_mgmt") + "/contractnegotiations/" + id + "/state",
    headers: { "X-Api-Key": bru.getEnvVar("connector_api_key") }
  });
  state = (r && r.data && r.data.state) || "";
}
bru.setVar("uip_wrong_state", state);''',
        tests='''test("negotiation accepted for processing (200)", function () { expect(res.getStatus()).to.equal(200); });
test("negotiation TERMINATED, no agreement", function () { expect(bru.getVar("uip_wrong_state")).to.equal("TERMINATED"); });''',
        docs="**What:** Bob asks for the inbox under `cx.core.qualityNotification:1`, which Alice did not offer: her connector terminates the negotiation.")

request(UIP, 18, "Bob offers his connect-to-child inbox", "POST", "{{provider_mgmt}}/assets", headers=API_KEY,
        body=uip_asset("child", "provider_bpn"),
        before=need("uip_child_asset_id", "No ids yet: send 10/01 first.") + '\nbru.setVar("uip_child_offered", "");',
        after='''// the access policy (Alice only), the usage policy (cx.core.industrycore:1) and the offer, like 10/02-04 on Alice's side
const headers = { "X-Api-Key": bru.getEnvVar("connector_api_key"), "Content-Type": "application/json" };
const mgmt = bru.getEnvVar("provider_mgmt");
const ctx = [ "https://w3id.org/catenax/2025/9/policy/odrl.jsonld", "https://w3id.org/catenax/2025/9/policy/context.jsonld",
              "https://w3id.org/edc/connector/management/v2" ];
const base = [ { leftOperand: "Membership", operator: "eq", rightOperand: "active" },
               { leftOperand: "FrameworkAgreement", operator: "eq", rightOperand: "DataExchangeGovernance:1.0" } ];
const pol = function (id, action, extra) {
  return { "@context": ctx, "@type": "PolicyDefinition", "@id": id,
           policy: { "@type": "Set", "@id": id, permission: [ { action: action, constraint: [ { and: base.concat([extra]) } ] } ] } };
};
const a = await bru.sendRequest({ method: "POST", url: mgmt + "/policydefinitions", headers: headers,
  data: pol(bru.getVar("uip_child_access_id"), "access", { leftOperand: "BusinessPartnerNumber", operator: "isAnyOf", rightOperand: [ bru.getEnvVar("consumer_bpn") ] }) });
const u = await bru.sendRequest({ method: "POST", url: mgmt + "/policydefinitions", headers: headers,
  data: pol(bru.getVar("uip_child_usage_id"), "use", { leftOperand: "UsagePurpose", operator: "isAnyOf", rightOperand: [ "cx.core.industrycore:1" ] }) });
const c = await bru.sendRequest({ method: "POST", url: mgmt + "/contractdefinitions", headers: headers, data: {
  "@context": [ "https://w3id.org/edc/connector/management/v2" ], "@type": "ContractDefinition", "@id": bru.getVar("uip_child_contract_id"),
  accessPolicyId: bru.getVar("uip_child_access_id"), contractPolicyId: bru.getVar("uip_child_usage_id"),
  assetsSelector: [ { "@type": "Criterion", operandLeft: "https://w3id.org/edc/v0.0.1/ns/id", operator: "=", operandRight: bru.getVar("uip_child_asset_id") } ]
} });
bru.setVar("uip_child_offered", [a, u, c].every(function (r) { return r && r.status === 200; }) ? "yes" : "no");''',
        tests='''test("asset created (200)", function () { expect(res.getStatus()).to.equal(200); });
test("access policy (Alice), usage policy and offer created", function () { expect(bru.getVar("uip_child_offered")).to.equal("yes"); });''',
        docs="""
**Who:** Bob (the supplier, now the **receiver**) → his connector.

**What:** connect-to-child goes the other way: the customer tells the supplier which assembly the supplier's part went
into, so the supplier can update its SingleLevelUsageAsBuilt. Bob offers an inbox typed
`cx-taxo:UniqueIdPushConnectToChildNotification`, version 2.1, for Alice only, purpose `cx.core.industrycore:1`.
""")
request(UIP, 19, "Alice finds Bob's inbox in his catalog by type", "POST", "{{consumer_mgmt}}/catalog/request", headers=API_KEY,
        body=catalog_body('{ "@type": "Criterion", "operandLeft": "\'http://purl.org/dc/terms/type\'.\'@id\'", "operator": "=", "operandRight": "%s" }' % UIP_TYPE["child"]),
        before=need("uip_child_asset_id", "No ids yet: send 10/01 first."),
        tests=uip_catalog_tests("child"),
        docs="**Who:** Alice → her connector → Bob's connector over DSP. **What:** the same discovery by type, for the child inbox.")
request(UIP, 20, "Alice signs for Bob's inbox (EDR)", "POST", "{{consumer_mgmt}}/edrs", headers=API_KEY,
        body=edr_request("uip_child_offer_id", "uip_child_asset_id", UIP_PURPOSE),
        before=need("uip_child_offer_id", "No inbox offer yet: send 10/19 first."),
        tests='''test("negotiation started (200)", function () { expect(res.getStatus()).to.equal(200); });
bru.setVar("uip_child_negotiation_id", res.getBody()["@id"]);
bru.setVar("uip_child_transfer_id", "");''',
        docs="**What:** contract negotiation and transfer in one go, for Bob's connect-to-child inbox.")
request(UIP, 21, "Wait for the EDR of Bob's inbox", "POST", "{{consumer_mgmt}}/edrs/request", headers=API_KEY,
        body=edr_query("uip_child"),
        before=need("uip_child_negotiation_id", "No negotiation yet: send 10/20 first.") + '\nbru.setVar("uip_child_transfer_id", "");',
        after=wait_edr("uip_child"),
        tests='''test("EDR ready (after " + bru.getVar("uip_child_poll_attempt") + " request(s))", function () { expect(bru.getVar("uip_child_edr_ready")).to.equal("yes"); });
test("contract agreed", function () { expect(bru.getVar("uip_child_agreement_id")).to.be.a("string").and.not.empty; });''',
        docs="**What:** waits until Alice holds the EDR for Bob's inbox.")
request(UIP, 22, "Get the address and token of Bob's inbox", "GET",
        "{{consumer_mgmt}}/edrs/{{uip_child_transfer_id}}/dataaddress?auto_refresh=true", headers=API_KEY,
        before=need("uip_child_transfer_id", "No EDR yet: send 10/20 and 10/21 first."),
        tests=uip_address_tests("child", "provider"),
        docs="**What:** the endpoint of Bob's data plane and a token for the connect-to-child inbox.")
request(UIP, 23, "Alice tells Bob where his part went (connect-to-child)", "POST", "{{uip_child_endpoint}}",
        headers=[("Authorization", "{{uip_child_token}}")],
        body='''{
  "header": {
    "messageId": "{{uip_child_message_id}}",
    "context": "IndustryCore-UniqueIDPush-ConnectToChild:2.1.0",
    "sentDateTime": "{{uip_sent}}",
    "senderBpn": "{{consumer_bpn}}",
    "receiverBpn": "{{provider_bpn}}",
    "version": "3.0.0"
  },
  "content": {
    "digitalTwinType": "PartInstance",
    "information": "The serialized part went into an assembly.",
    "listOfItems": [
      {
        "catenaXId": "{{uip_item_id}}",
        "parentItems": [
          {
            "quantity": { "value": 1, "unit": "unit:piece" },
            "createdOn": "{{uip_sent}}",
            "lastModifiedOn": "{{uip_sent}}",
            "isOnlyPotentialParent": false,
            "businessPartner": "{{consumer_bpn}}",
            "catenaXId": "{{uip_assembly_id}}"
          }
        ]
      }
    ]
  }
}''',
        before=need("uip_child_token", "No token yet: send 10/22 first."),
        tests='''test("accepted: 201 from the inbox, delivered as 200 by the data plane", function () { expect(res.getStatus()).to.equal(200); });
test("the inbox confirms this messageId", function () { expect(res.getBody().received).to.equal(bru.getVar("uip_child_message_id")); });''',
        docs="""
**Who:** Alice → **Bob's data plane** → Bob's inbox.

**What:** the connect-to-child notification: Bob's part (the Catena-X id from 10/09) went into Alice's assembly, as a
SingleLevelUsageAsBuilt entry (`parentItems`: quantity, dates, Alice's BPN, the assembly's id). Bob can update his
usage aspect from it.
""")
request(UIP, 24, "A connect-to-parent message at the child inbox is refused (400)", "POST", "{{uip_child_endpoint}}",
        headers=[("Authorization", "{{uip_child_token}}")],
        body=uip_parent_note(message="{{uip_wrong_kind_message_id}}", sender="{{consumer_bpn}}", receiver="{{provider_bpn}}"),
        before=need("uip_child_token", "No token yet: send 10/22 first.") + "\n" + uip_new_message("uip_wrong_kind_message_id"),
        tests='''test("400: the context belongs to the other endpoint", function () { expect(res.getStatus()).to.equal(400); });
test("the inbox names the context", function () { expect(JSON.stringify(res.getBody())).to.contain("context"); });''',
        docs="**What:** each endpoint takes its own `context`; a ConnectToParent message sent to the connect-to-child inbox is malformed there (400).")
request(UIP, 25, "Bob's backend has it, from Alice", "GET",
        "{{uniqueid_inbox}}/{{provider_bpn}}/uniqueidpush/received?messageId={{uip_child_message_id}}",
        before=need("uip_child_message_id", "No ids yet: send 10/01 first."),
        after=uip_received("child", "provider_mgmt"),
        tests='''const e = res.getBody() || {};
const item = (((e.notification || {}).content || {}).listOfItems || [])[0] || {};
const parent = (item.parentItems || [])[0] || {};
test("status 200", function () { expect(res.getStatus()).to.equal(200); });
test("a connect-to-child notification", function () { expect(e.kind).to.equal("connect-to-child"); });
test("Edc-Bpn is Alice: set by Bob's data plane from the contract", function () { expect(e.edcBpn).to.equal(bru.getEnvVar("consumer_bpn")); });
test("it came under Bob's agreement for this inbox", function () { expect(bru.getVar("uip_child_agreement_asset")).to.equal(bru.getVar("uip_child_asset_id")); });
test("Bob's part and Alice's assembly arrived as sent", function () {
  expect(item.catenaXId).to.equal(bru.getVar("uip_item_id"));
  expect(parent.catenaXId).to.equal(bru.getVar("uip_assembly_id"));
});''',
        docs="**Who:** Bob's application → his inbox backend, then his connector. **What:** the notification, its sender as the data plane named it, and its agreement.")
request(UIP, 26, "Alice and Bob withdraw the inbox offers", "DELETE", "{{consumer_mgmt}}/contractdefinitions/{{uip_parent_contract_id}}",
        headers=API_KEY, before=need("uip_parent_contract_id", "No ids yet: send 10/01 first."),
        after='''// the rest: Bob's offer, and the four policies
const h = { "X-Api-Key": bru.getEnvVar("connector_api_key") };
const del = async function (mgmt, kind, id) {
  const r = await bru.sendRequest({ method: "DELETE", url: bru.getEnvVar(mgmt) + "/" + kind + "/" + bru.getVar(id), headers: h })
    .catch(function (e) { return { status: e.status || (e.response && e.response.status) }; });
  return r && r.status;
};
const codes = [
  await del("provider_mgmt", "contractdefinitions", "uip_child_contract_id"),
  await del("consumer_mgmt", "policydefinitions", "uip_parent_access_id"),
  await del("consumer_mgmt", "policydefinitions", "uip_parent_usage_id"),
  await del("provider_mgmt", "policydefinitions", "uip_child_access_id"),
  await del("provider_mgmt", "policydefinitions", "uip_child_usage_id")
];
bru.setVar("uip_cleanup_codes", codes.join(","));''',
        tests='''test("Alice's offer deleted (204)", function () { expect(res.getStatus()).to.equal(204); });
test("Bob's offer and the four policies deleted (204 each)", function () { expect(bru.getVar("uip_cleanup_codes")).to.equal("204,204,204,204,204"); });''',
        docs="**What:** both inbox offers and their policies are withdrawn: nobody can sign for the inboxes any more.")
request(UIP, 27, "The inbox assets stay (409)", "DELETE", "{{consumer_mgmt}}/assets/{{uip_parent_asset_id}}", headers=API_KEY,
        before=need("uip_parent_asset_id", "No ids yet: send 10/01 first."),
        after='''const r = await bru.sendRequest({ method: "DELETE", url: bru.getEnvVar("provider_mgmt") + "/assets/" + bru.getVar("uip_child_asset_id"),
  headers: { "X-Api-Key": bru.getEnvVar("connector_api_key") } }).catch(function (e) { return { status: e.status || (e.response && e.response.status) }; });
bru.setVar("uip_child_asset_delete", r && r.status);''',
        tests='''test("Alice's inbox kept (409): an agreement references it", function () { expect(res.getStatus()).to.equal(409); });
test("Bob's inbox kept (409) too", function () { expect(Number(bru.getVar("uip_child_asset_delete"))).to.equal(409); });''',
        docs="**What:** both inbox assets are referenced by agreements, so the connectors keep them (409): contracts keep their history.")


# ---------------------------------------------------------------------------------------------------------------- env
env = [("provider_mgmt", "http://127.0.0.1:19181/management/v4"), ("provider_dsp", "http://provider:8082/api/v1/dsp/2025-1"),
       ("provider_did", "did:web:identityhub%3A7083:provider"), ("provider_bpn", "BPNL000000000001"),
       ("consumer_mgmt", "http://127.0.0.1:29181/management/v4"), ("consumer_did", "did:web:identityhub%3A7083:consumer"),
       ("consumer_bpn", "BPNL000000000002"), ("partner_mgmt", "http://127.0.0.1:39181/management/v4"),
       ("partner_did", "did:web:identityhub%3A7083:partner"), ("partner_bpn", "BPNL000000000003"), ("other_bpn", "BPNL000000000099"), ("unknown_bpn", "BPNL00000000NONE"),
       ("connector_api_key", "password"), ("dtr_api", "http://127.0.0.1:14243/api/v3"), ("dtr_internal", "http://dtr:4243/api/v3"),
       ("data_server", "http://127.0.0.1:19080"), ("data_server_internal", "http://submodelserver:8080"),
       ("dataplane_internal", "http://tx-data-proxy:8080"), ("dataplane_public", "http://127.0.0.1:19190"),
       ("consumer_dsp", "http://consumer:8082/api/v1/dsp/2025-1"),
       ("uniqueid_inbox", "http://127.0.0.1:19083"), ("uniqueid_inbox_internal", "http://uniqueid-inbox:8080")]
with out(os.path.join(OUT, "environments", "edc10-local.yml")) as f:
    f.write("variables:\n" + "".join(f"  - name: {k}\n    value: {v}\n" for k, v in env))

sweep()
