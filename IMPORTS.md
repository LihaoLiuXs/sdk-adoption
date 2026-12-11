# Private evidence formats · v1

Each import is a CSV with column names or a JSON array of objects. A file is validated before its receipt becomes visible. Extra provider columns are discarded. Keep records from tests in a separate data directory. Explicit mock records are rejected. The date format is YYYY-MM-DD. Event timestamps require ISO 8601 with a UTC offset. Store sensitive correspondence separately and use a short opaque reference to retrieve it.

**Maven package events.** Use the documented Scarf fields below. Supply one publisher feed per archive. Scope the source file to package activity for the exact Maven group. The adapter accepts `com.salesforce.multicloudj:artifact` and rejects rows with another group or pixel events. If the publisher export uses a different artifact representation, retain the original privately, inspect the scope, and map it explicitly into this format. Unknown mappings should remain unresolved. A provider event ID deduplicates rows across all imported parts. Conflicting representations in the same month stop the report for review. Missing IDs require review before import. No private live export was required to develop this adapter.

```csv
id,time,type,package,version,origin_company,origin_domain,origin_connection_type,confidence,mtc_quota_exceeded
```

Only the first four fields are mandatory. The quota flag suppresses any supplied identity. Empty identity remains unresolved. Shared hosting and internal domains are labeled. The provider's confidence is a match score. A hostname does not verify a legal entity, independence, a person's employer or production use. The source URL and current field definitions are in [Scarf Data Export](https://docs.scarf.sh/data-export/).

**Workspace company rollups.** Import one complete workspace snapshot per file. The latest imported snapshot replaces the previous one in the view. Preserve each prior report if snapshots need to be compared. The standard rollup contains workspace-wide observations and has unknown artifact scope. It contributes no monthly SDK event counts. Use the documented date prefix for `last_seen`.

```csv
company_name,company_domain,funnel_stage,last_seen
```

**Confirmations.** Verification is a manual decision. Retain the signed or otherwise verifiable first-party evidence in the private source referenced here. Use the date on which use is evidenced. The environment is one of evaluation, development, test, production or unspecified. The relationship is independent, internal or unknown. Verify independently before assigning the independent label. Confidential-use permission must be yes. Public naming defaults to no in your review process and is separately recorded. Only verified independent domains observed within the selected period enter that metric. No public output is generated.

```csv
project,organization,domain,environment,evidence_date,reference,verification,relationship,confidential_use,public_naming
```

**Downstream review.** Set project to python or java. Start from `candidates.csv`, inspect the file and its dependency at a commit, then record the repository owner/name, full commit SHA, file path and decision. Accepted records require independent status and a dependency declaration, resolved lock entry or corroborated import specific to this SDK. Generic imports, mirrors, indexes, applicant demos, contributor forks, and links alone cannot qualify. Select a basis of dependency, resolved_lock, corroborated_import, demo, fork, index, unrelated, discussion or other. Decisions are accepted, rejected or needs_review. Use a short plain-text rationale. The latest review per project and repository governs the reported repository count.

```csv
project,repository,revision,path,evidence_date,decision,basis,relationship,rationale
```

**Future runtime evidence.** A normalized local import for a separately authorized Python feed. The successful-operation flag must be true and the event ID stable across deliveries. Event IDs identify individual observations. No SDK instrumentation ships in this tool. Do not include workload identifiers, addresses, tokens or payloads.

```csv
project,id,event_time,sdk_version,service,provider,operation_succeeded
```

**Historical bundle.** The optional research ZIP contains a `Research_Bundle/MANIFEST.json` with path, byte length and SHA-256 per entry, and a `baseline/historical_baseline.json`. The importer checks each listed entry against the supplied manifest, archives the original bytes, and uses the supplied transcription for display. These checks establish file integrity against the manifest. Screenshot capture dates, exact period bounds, production deployment and private provider scoring can remain unknown. Historical screenshot panels stay outside the monthly series.

**Metric and provenance conventions.** Units are package downloads, reported days, provider package events, anonymous successful-operation events, named domains, or reviewed repositories. Each uses its own evidence class. A null value means unknown. Distribution names use PyPI normalization for spelling differences; renamed distributions retain distinct download series. A source receipt records its query/URL, status, fetched UTC time, project or package association, and SHA-256 reference when available. The manifest fixes the source set, local import receipts and methodology. CI downloads and installs by the SDK maintainers remain possible. No cross-project population total is computed.
