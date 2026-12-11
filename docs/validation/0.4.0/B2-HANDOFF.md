# B2 — independent engineering checkpoint

Owner instruction 2026-12-11: B2 is independent of B1/C, mandatory before E acceptance. Do not promote reconstructed r2. Tested recipe: a26484e16b6833870fed28ea7207802c57814f27; [CI 48858153232](https://github.com/fLex0id/HyTr/actions/runs/48858153232).

Both architectures completed first build/test. x86_64 passed graph validation and all 33 config tests on first and offline repeat, but historic SHA differs and repeat candidate bytes differ; B2 FAIL/OPEN. ARM repeat still running at this observation. Archive links and exact digests below; original CI artifacts include all diagnostic JSON, lock, checksums, wheels, package archive and both unapproved binaries when produced. CI artifacts expire; this branch preserves the recipe and durable text evidence, not a second permanent copy of the large ZIPs.

```json
{
  "jobs": [
    {
      "id": 150241457381,
      "name": "preflight",
      "status": "completed",
      "conclusion": "success",
      "steps": [
        {
          "name": "Set up job",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Run bash -n components/trusttunnel-client/prepare-toolchain.sh",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Post Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Complete job",
          "status": "completed",
          "conclusion": "success"
        }
      ]
    },
    {
      "id": 150241536575,
      "name": "rebuild (aarch64, ubuntu-24.04-arm)",
      "status": "in_progress",
      "conclusion": null,
      "steps": [
        {
          "name": "Set up job",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Run actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Acquire and record pinned reconstruction toolchain",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Enforce Conan graph and build/test unapproved candidate",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Repeat from fresh source and restored exact graph without network",
          "status": "in_progress",
          "conclusion": null
        },
        {
          "name": "Upload diagnostics and candidate (never production)",
          "status": "pending",
          "conclusion": null
        },
        {
          "name": "Post Run actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065",
          "status": "pending",
          "conclusion": null
        },
        {
          "name": "Post Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "pending",
          "conclusion": null
        },
        {
          "name": "Post Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "pending",
          "conclusion": null
        },
        {
          "name": "Post Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "pending",
          "conclusion": null
        },
        {
          "name": "Post Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "pending",
          "conclusion": null
        }
      ]
    },
    {
      "id": 150241536768,
      "name": "rebuild (x86_64, ubuntu-24.04)",
      "status": "completed",
      "conclusion": "failure",
      "steps": [
        {
          "name": "Set up job",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Run actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Acquire and record pinned reconstruction toolchain",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Enforce Conan graph and build/test unapproved candidate",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Repeat from fresh source and restored exact graph without network",
          "status": "completed",
          "conclusion": "failure"
        },
        {
          "name": "Upload diagnostics and candidate (never production)",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Post Run actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065",
          "status": "completed",
          "conclusion": "skipped"
        },
        {
          "name": "Post Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Post Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Post Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Post Run actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
          "status": "completed",
          "conclusion": "success"
        },
        {
          "name": "Complete job",
          "status": "completed",
          "conclusion": "success"
        }
      ]
    }
  ],
  "artifacts": [
    {
      "id": 16561518718,
      "name": "r2-reconstruction-x86_64-not-for-production",
      "digest": "sha256:9201499aa4ac08221b8927334cfb256bbcc882845128b5f56e7c27ce5fc85074",
      "size": 322903907,
      "expires": "2027-03-11T19:26:13Z",
      "url": "https://github.com/fLex0id/HyTr/actions/runs/48858153232/artifacts/16561518718"
    }
  ]
}
```

Full historical refs and previous diagnostic evidence remain in Git. Next work: obtain ARM final result, compare ELF/debug sections and exact first/replay SHA, explain differences and fix only practical reproducibility requirements; preserve approved digests. Workflow push scoped to engineering branch. No publication or runtime changes.

## Selected x86_64 log evidence

```text
2026-12-11T19:27:19.7745170Z PASS exact reconstructed environment inventory and tool binary digests
2026-12-11T19:27:34.0517226Z PASS 25 exact unique packages and locked graph topology
2026-12-11T19:27:50.2647454Z Created package revision cd2b5a9bc85857e94912ce598cd1c54f
2026-12-11T19:27:50.2648418Z Full package reference: brotli/1.1.0#3f631ef77008f7b5eb388780116371a3:547ed4b336c5d86a4b6b51250cc621d85d479831#cd2b5a9bc85857e94912ce598cd1c54f
2026-12-11T19:27:53.3400482Z Created package revision 3b55f5102743fdce4ccc3fc1802fc8bb
2026-12-11T19:27:53.3401442Z Full package reference: fmt/12.1.0#6baf0fb8351783472b94ee6e36232391:703ef5b60a2dfbcf4619b04d4c4eba907f476568#3b55f5102743fdce4ccc3fc1802fc8bb
2026-12-11T19:28:01.3196461Z Created package revision 55fa9ad83dab6855b7a54752e909a735
2026-12-11T19:28:01.3197459Z Full package reference: gtest/1.14.0#f8f0757a574a8dd747d16af62d6eb1b7:c45f4678929ce7c666674e1e5d3eca447d902b4c#55fa9ad83dab6855b7a54752e909a735
2026-12-11T19:28:01.9254965Z Created package revision fbfcfcb4866a068e1d7e7e584a0c9a01
2026-12-11T19:28:01.9257992Z Full package reference: http_parser/2.9.4#98d91690d6fd021e9e624218a85d9d97:ede171c3a60886e685e4b93194d60fc794114151#fbfcfcb4866a068e1d7e7e584a0c9a01
2026-12-11T19:28:02.1946101Z Created package revision 30038da9a04d4575dda8f2d2331331f6
2026-12-11T19:28:02.1946864Z Full package reference: klib/2021-04-06@adguard/oss#d79c40384bfe661c91c75ad1615bff0d:70564ad2a13f81b800434babacb9347590dd935d#30038da9a04d4575dda8f2d2331331f6
2026-12-11T19:28:07.3098268Z Created package revision 633ceac195994a089b24d7b66bd51cfa
2026-12-11T19:28:07.3099056Z Full package reference: libsodium/1.0.18@adguard/oss#812e2406acd49c4ba9a89a454b57315b:70564ad2a13f81b800434babacb9347590dd935d#633ceac195994a089b24d7b66bd51cfa
2026-12-11T19:28:09.4830818Z Created package revision 11ed194e913b5363d6ca9632f90b4418
2026-12-11T19:28:09.4831835Z Full package reference: libuv/1.41.0@adguard/oss#1c1c2b1dfe58480a54ddf7a71a3ac806:70564ad2a13f81b800434babacb9347590dd935d#11ed194e913b5363d6ca9632f90b4418
2026-12-11T19:28:10.7621958Z Created package revision e38dec7173099f528a44141ca97f4907
2026-12-11T19:28:10.7622743Z Full package reference: llhttp/9.3.0@adguard/oss#ebb550d331653830ecbc968d45d59bbb:ede171c3a60886e685e4b93194d60fc794114151#e38dec7173099f528a44141ca97f4907
2026-12-11T19:28:20.1815729Z Created package revision 9c3a2c054d7300bca5ffc0aa42665ffe
2026-12-11T19:28:20.1816692Z Full package reference: nghttp2/1.56.0@adguard/oss#599fa87f0fed26ca072befe40974b3a1:70564ad2a13f81b800434babacb9347590dd935d#9c3a2c054d7300bca5ffc0aa42665ffe
2026-12-11T19:28:22.3944708Z Created package revision 1e8da82f9a13ed81c7e432d13d42c857
2026-12-11T19:28:22.3945693Z Full package reference: nghttp3/1.0.0@adguard/oss#eebebee4f2e7e2f96ff6604c29ec9232:57e4b3ed2e1d6d96bfcc3d763099bd43c2529ea0#1e8da82f9a13ed81c7e432d13d42c857
2026-12-11T19:29:45.6725791Z Created package revision 2439e4e5f1db49e148af54c9280893cf
2026-12-11T19:29:45.6726854Z Full package reference: openssl/boring-2026-05-08@adguard/oss#08021d2cc686dcba76939464c867590a:70564ad2a13f81b800434babacb9347590dd935d#2439e4e5f1db49e148af54c9280893cf
2026-12-11T19:29:52.5474779Z Created package revision 21ca9c74cd6b367c9759372384df5a77
2026-12-11T19:29:52.5475544Z Full package reference: pcre2/10.37@adguard/oss#73864ed3c4d8e34486bc484dc3e133e4:8c8cc5e8bb5f18b05df2ad6dd372fffe7c12423c#21ca9c74cd6b367c9759372384df5a77
2026-12-11T19:29:53.1437584Z Created package revision 1f251900fda8085b0784d352b59b34dc
2026-12-11T19:29:53.1439325Z Full package reference: tldregistry/2022-12-26@adguard/oss#45b0964264aaf68f25514d9fa3f9558a:57e4b3ed2e1d6d96bfcc3d763099bd43c2529ea0#1f251900fda8085b0784d352b59b34dc
2026-12-11T19:29:54.6012190Z Created package revision 5d9c780a0e6f253aa280082e714521b7
2026-12-11T19:29:54.6012934Z Full package reference: zlib/1.3.1#cac0f6daea041b0ccf42934163defb20:ede171c3a60886e685e4b93194d60fc794114151#5d9c780a0e6f253aa280082e714521b7
2026-12-11T19:30:04.6397573Z Created package revision 5fe214da82f09f9fd5f0bfe9906093e6
2026-12-11T19:30:04.6398520Z Full package reference: ada/2.7.4#e86909dd9cb9714ca39dbc12f7f41053:70564ad2a13f81b800434babacb9347590dd935d#5fe214da82f09f9fd5f0bfe9906093e6
2026-12-11T19:30:16.4248504Z Created package revision 74251ceb38b81c30c251b1148114cbd6
2026-12-11T19:30:16.4249514Z Full package reference: libevent/2.1.11@adguard/oss#45439965b7fda35209c2cb2577dc43ae:ce7a01ac760d86d0723767dec17528aa3734b393#74251ceb38b81c30c251b1148114cbd6
2026-12-11T19:30:19.9517923Z Created package revision c0d4d4993815862b23c9ae4b9c076685
2026-12-11T19:30:19.9519121Z Full package reference: ngtcp2/1.22.1@adguard/oss#198f107a2e694ab16fd51e1033da0f0b:ce7a01ac760d86d0723767dec17528aa3734b393#c0d4d4993815862b23c9ae4b9c076685
2026-12-11T19:30:22.3172224Z Created package revision c991735c8b01888d63e97d39d2bd3c77
2026-12-11T19:30:22.3173088Z Full package reference: ldns/2021-03-29@adguard/oss#fd1352e56cca9b0313c7f006f663e053:eaa10d13b8bdcbb4e7be35e9873cf9f925a7c19a#c991735c8b01888d63e97d39d2bd3c77
2026-12-11T19:30:38.4253885Z Created package revision 7ded8362ac6a1b9d44aff0393687dbdc
2026-12-11T19:30:38.4255277Z Full package reference: native_libs_common/8.2.1@adguard/oss#918dec258614765223adc6b50e9e09ed:9ad06167deeadb926def9373aa1d00d2dd2230f0#7ded8362ac6a1b9d44aff0393687dbdc
2026-12-11T19:31:31.3698187Z Created package revision 27e8a4dbae9fbfb93f30d3c5312b6b93
2026-12-11T19:31:31.3699136Z Full package reference: dns-libs/2.11.0-alpha.2@adguard/oss#9466ff1be94fd7253a7a32eec5616d2c:6926e4b4e9840df624c1fab86c8df5f49e3f7b6e#27e8a4dbae9fbfb93f30d3c5312b6b93
2026-12-11T19:31:31.5397543Z PASS 25 exact unique packages and locked graph topology
2026-12-11T19:33:43.0656429Z 100% tests passed, 0 tests failed out of 33
2026-12-11T19:34:32.6851971Z component registry: SHA256 mismatch: /home/runner/work/_temp/r2/trusttunnel_client-hytr-1.3.0-r2-x86_64
2026-12-11T19:34:32.6947929Z HISTORICAL_BYTES_DIFFER_UNAPPROVED
2026-12-11T19:34:43.3761243Z PASS 25 exact unique packages and locked graph topology
2026-12-11T19:36:49.9443440Z 100% tests passed, 0 tests failed out of 33
2026-12-11T19:36:50.0643009Z NEW_FROZEN_PROCESS_BYTES_DIFFER
2026-12-11T19:37:02.4327565Z SHA256 digest of uploaded artifact zip is 9201499aa4ac08221b8927334cfb256bbcc882845128b5f56e7c27ce5fc85074
2026-12-11T19:37:02.7680880Z Artifact r2-reconstruction-x86_64-not-for-production.zip successfully finalized. Artifact ID 16561518718
2026-12-11T19:37:02.7681878Z Artifact r2-reconstruction-x86_64-not-for-production has been successfully uploaded! Final size is 322903907 bytes. Artifact ID is 16561518718
```
