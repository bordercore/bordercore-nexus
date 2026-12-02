# NAT-free Lambda networking

The four VPC functions use private IPv4 for Bordercore services and outbound
IPv6 for the external services that support it. This setup does not provide
access to arbitrary IPv4-only websites.

| Dependency | Route |
| --- | --- |
| Django REST API (`www.bordercore.com:443`) | Private Route 53 A record to `172.31.5.15`, with the existing hostname and TLS verification |
| Elasticsearch | Private IPv4 in the VPC |
| EFS | Existing private mount targets and access point |
| S3 in `us-east-1` | Existing S3 gateway endpoint |
| OpenAI | IPv6 through the egress-only internet gateway |
| Lambda Invoke API | `https://lambda.us-east-1.api.aws` over IPv6 |
| `cl100k_base` tokenizer data | Bundled into the CreateEmbeddings container during its build |

IndexBlob sets `AWS_ENDPOINT_URL_LAMBDA` so its existing Boto3 clients select
Lambda's dual-stack endpoint. This service-specific setting leaves S3 on its
existing IPv4 endpoint. Do not enable SDK dual-stack endpoints globally without
checking the S3 gateway endpoint's supported address family.

CreateEmbeddings sets `TIKTOKEN_CACHE_DIR` in its Dockerfile and warms
`cl100k_base` while building the image. A build runner needs internet access;
the deployed function reads the cache from its read-only image. If the encoding
or tiktoken version changes, rebuild the image and repeat an offline tokenizer
smoke test. Runtime cache misses can attempt to reach an IPv4-only download host.

## Network resources

Region: `us-east-1`. VPC: `vpc-2f389e55`.

| Resource | Identifier |
| --- | --- |
| NAT-free dual-stack subnet, `us-east-1c` | `subnet-0df20ad6eae92f3c8` (`172.31.110.0/24`) |
| Route table | `rtb-076452546fd7e0280` |
| Egress-only internet gateway | `eigw-0c7543ab87a788658` |
| Existing private-access security group | `sg-bfa013fe` |
| Additional outbound IPv6 HTTPS security group | `sg-04502fd6430a66144` |
| Subnet network ACL | `acl-08d423261992ef3b1` |
| Existing S3 gateway endpoint | `vpce-04b1452edd90d0f6f` |
| Private hosted zone, exact name `www.bordercore.com` | `Z07900911C3CLWFYVPMGS` |

The new route table has local routes, the S3 endpoint route, and `::/0` to the
egress-only gateway. It has **no IPv4 default route and no NAT route**. Both
security groups are necessary: the existing group is recognized by the private
services' inbound rules, and the additional group permits outbound IPv6 TCP 443.
The private hosted zone affects this VPC only; public DNS is unchanged. Update
its A record if the Django instance's private address changes.

The shared network resources were provisioned separately from these Lambda SAM
stacks. The function templates and deployment scripts refer to those existing
resources; deploying a function does not recreate them. The migration initially
updates Lambda configuration directly, so CloudFormation configuration remains
drifted until the corresponding updated template is deployed. Do not deploy an
older checkout, which would restore the old subnet settings.

## Rollout and smoke tests

Keep the original subnet `subnet-09460047abea1c3bd`, route table
`rtb-02233d073869a0a45`, and NAT gateway `nat-0f1d37570713fbf67` during validation.
Its route table also has the S3 endpoint association, so rollback still uses
private S3 access.

1. Bundle the tokenizer; test offline with no network and a read-only filesystem,
   then run the exact image in an isolated sandbox and its text-only production
   handler. Preserve the previous image digest for rollback.
2. Create private Django DNS and verify authenticated read-only HTTPS through
   actual VPC DNS. Allow cached public DNS answers to expire before advancing.
3. Associate the original private route table with the S3 endpoint and repeat
   dependency smoke tests while NAT is still present.
4. Create and test the separate dual-stack subnet. Verify no public IPv4 route
   exists, an IPv4 connection fails, and every required dependency still works.
5. For each function, clone its exact deployed image into a sandbox using the
   new subnet, run safe smoke tests, then update the production configuration
   with a RevisionId guard. Verify the image digest and network configuration,
   and repeat the safe smoke tests before moving the next function.
6. Observe normal application activity before retiring NAT. Synthetic network
   tests and empty events do not establish full indexing or thumbnail workflow
   correctness.

The exact-image checks use synthetic text embeddings for CreateEmbeddings and
CreateImageEmbedding. IndexBlob and CreateCollectionThumbnail accept an empty
`Records` list for startup checks; dependency probes separately check Django,
Elasticsearch, EFS, S3 and Lambda invocation. These empty-event checks do not run
indexing or generate collection covers. Never use production uploads or data
writes as test fixtures. Sandbox S3 writes must target a dedicated temporary
bucket with a restricted execution role.

Screenshot capture, SnarfFavicon and UpdateFeeds stay outside this customer VPC
and retain their Lambda-managed internet access. CreateThumbnail is not moved by
this migration. The single Availability Zone matches the previous arrangement;
this migration does not add multi-AZ resilience.

## Rollback and eventual NAT retirement

While NAT is retained, restore a function to the original subnet and only
`sg-bfa013fe`, with `Ipv6AllowedForDualStack: false`. Use its current RevisionId
as an optimistic concurrency guard. For IndexBlob, restore the previous
`AWS_ENDPOINT_URL_LAMBDA` value (normally absent). Leave the bundled tokenizer
in place unless that release itself needs rollback. Wait for a successful
Lambda update and rerun safe smoke tests. Network configuration updates may
introduce cold starts; do not promise zero downtime.

The private DNS record and S3 endpoint association work with either subnet and
can remain during a function rollback. If private DNS itself needs rollback,
remove this task's private A record and hosted zone after checking for newer
records or associations. Public DNS then resumes after resolver caches expire.

Retire NAT only after normal workflows have been observed, error/retry/dead-letter
metrics are healthy, and an inventory confirms no other workload or route table
still needs it. Delete the old NAT route and gateway, wait for gateway deletion,
then release its EIP `eipalloc-0943cc55922c9c93b` after confirming it is unassociated.
Do not release the gateway EIP while retaining the gateway for rollback. Deletion
ends the quick rollback path and must be treated as a separate final step.

Migration evidence and guarded scripts are stored locally under
`/home/jerrell/work/aws-nat-migration-2026-12-02/`. The earlier network validation
report is `/home/jerrell/work/aws-nat-free-validation-2026-12-02.md`.
