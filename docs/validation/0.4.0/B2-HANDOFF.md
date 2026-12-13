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

## Final CI result (supersedes earlier in-progress observation)

Both architectures: first build PASS, 33/33 config tests; offline replay compiled and passed 33/33 tests; both historic and new repeat byte comparisons FAIL. Overall run FAIL. No approved binary changed.

| Diagnostic ZIP | SHA256 | Retention |
|---|---|---|
| [x86_64 16561518718](https://github.com/fLex0id/HyTr/actions/runs/48858153232/artifacts/16561518718) | 9201499aa4ac08221b8927334cfb256bbcc882845128b5f56e7c27ce5fc85074 | 2027-03-11T19:26:13Z |
| [aarch64 16561144749](https://github.com/fLex0id/HyTr/actions/runs/48858153232/artifacts/16561144749) | deb7258f04eb5a0a9dc6c750b86fa85fb30126a219983ebce47c170aeb01befa | 2027-03-11T19:26:13Z |

B2 deferred, not passed. Before E acceptance, retrieve these archives (before expiry), compare exact ELF and debug sections, identify repeatability differences, and validate a practically sufficient pinned build. Do not infer the original byte identity. No runtime promotion.

### Selected ARM log evidence

```text
2026-12-11T19:26:54.2139960Z PASS exact reconstructed environment inventory and tool binary digests
2026-12-11T19:27:18.4277898Z PASS 25 exact unique packages and locked graph topology
2026-12-11T19:27:26.7604975Z Created package revision ce050623d8e54dfd0d1dafafdbbd81ab
2026-12-11T19:27:26.7605974Z Full package reference: brotli/1.1.0#3f631ef77008f7b5eb388780116371a3:a47f89988d1736cf3d0a16a2b555ac9d8493e9da#ce050623d8e54dfd0d1dafafdbbd81ab
2026-12-11T19:27:31.3776879Z Created package revision 7caf69b5cef2f6a98ee9e784254006af
2026-12-11T19:27:31.3777875Z Full package reference: fmt/12.1.0#6baf0fb8351783472b94ee6e36232391:e3d3354d5848f5b9c5a42ba5da91d8ac9b002baf#7caf69b5cef2f6a98ee9e784254006af
2026-12-11T19:27:44.1843348Z Created package revision 4717024e125cd53eedfe8652faa90a97
2026-12-11T19:27:44.1844555Z Full package reference: gtest/1.14.0#f8f0757a574a8dd747d16af62d6eb1b7:4dc2260fbdc1151d08f79cb75b48ef9b6fcf3ad0#4717024e125cd53eedfe8652faa90a97
2026-12-11T19:27:45.0686897Z Created package revision b8aa47d0eaf534812e37ae3acc871fcc
2026-12-11T19:27:45.0688105Z Full package reference: http_parser/2.9.4#98d91690d6fd021e9e624218a85d9d97:420a317b503d8e85884106b5054ce431482c9217#b8aa47d0eaf534812e37ae3acc871fcc
2026-12-11T19:27:45.5535713Z Created package revision ac5bbabd37b83176ac7a030d5a703802
2026-12-11T19:27:45.5536774Z Full package reference: klib/2021-04-06@adguard/oss#d79c40384bfe661c91c75ad1615bff0d:3841abf6aeaeb6ef9ae90b6022cb5752a8251f6a#ac5bbabd37b83176ac7a030d5a703802
2026-12-11T19:27:52.0420787Z Created package revision b742e495e833fe5abe50e25653b15927
2026-12-11T19:27:52.0421838Z Full package reference: libsodium/1.0.18@adguard/oss#812e2406acd49c4ba9a89a454b57315b:3841abf6aeaeb6ef9ae90b6022cb5752a8251f6a#b742e495e833fe5abe50e25653b15927
2026-12-11T19:27:55.2318606Z Created package revision c16d42bd2732c103b198c56c67b76060
2026-12-11T19:27:55.2319652Z Full package reference: libuv/1.41.0@adguard/oss#1c1c2b1dfe58480a54ddf7a71a3ac806:3841abf6aeaeb6ef9ae90b6022cb5752a8251f6a#c16d42bd2732c103b198c56c67b76060
2026-12-11T19:27:57.1117537Z Created package revision 8050b98f2e36b255d4f8c844731a2297
2026-12-11T19:27:57.1118549Z Full package reference: llhttp/9.3.0@adguard/oss#ebb550d331653830ecbc968d45d59bbb:420a317b503d8e85884106b5054ce431482c9217#8050b98f2e36b255d4f8c844731a2297
2026-12-11T19:28:09.5087566Z Created package revision 8cb91f4d441fdef8e672759894f456ce
2026-12-11T19:28:09.5088610Z Full package reference: nghttp2/1.56.0@adguard/oss#599fa87f0fed26ca072befe40974b3a1:3841abf6aeaeb6ef9ae90b6022cb5752a8251f6a#8cb91f4d441fdef8e672759894f456ce
2026-12-11T19:28:12.2706721Z Created package revision ac3b06e0347ca45fc87ef9de163ec004
2026-12-11T19:28:12.2707764Z Full package reference: nghttp3/1.0.0@adguard/oss#eebebee4f2e7e2f96ff6604c29ec9232:a03e2b58b594202eaeb4e0a533f96e8bc7604ca3#ac3b06e0347ca45fc87ef9de163ec004
2026-12-11T19:29:50.3413974Z Created package revision 070ebdc8a041dc2abbc135bc04b5bc71
2026-12-11T19:29:50.3415267Z Full package reference: openssl/boring-2026-05-08@adguard/oss#08021d2cc686dcba76939464c867590a:3841abf6aeaeb6ef9ae90b6022cb5752a8251f6a#070ebdc8a041dc2abbc135bc04b5bc71
2026-12-11T19:29:58.2583153Z Created package revision ba0366ed7fca2ab65a69848266a63392
2026-12-11T19:29:58.2584296Z Full package reference: pcre2/10.37@adguard/oss#73864ed3c4d8e34486bc484dc3e133e4:ec7a699eb50667d53e5e23bef5d69262c4ad40ac#ba0366ed7fca2ab65a69848266a63392
2026-12-11T19:29:59.2113729Z Created package revision ea8f89727b9226f4f472e7cded19656e
2026-12-11T19:29:59.2114882Z Full package reference: tldregistry/2022-12-26@adguard/oss#45b0964264aaf68f25514d9fa3f9558a:a03e2b58b594202eaeb4e0a533f96e8bc7604ca3#ea8f89727b9226f4f472e7cded19656e
2026-12-11T19:30:01.3229712Z Created package revision 991d1355a0d98f509417929e02fdb0df
2026-12-11T19:30:01.3230675Z Full package reference: zlib/1.3.1#cac0f6daea041b0ccf42934163defb20:420a317b503d8e85884106b5054ce431482c9217#991d1355a0d98f509417929e02fdb0df
2026-12-11T19:30:16.9265785Z Created package revision fe8e82721583ce29accecbe800a46644
2026-12-11T19:30:16.9266810Z Full package reference: ada/2.7.4#e86909dd9cb9714ca39dbc12f7f41053:3841abf6aeaeb6ef9ae90b6022cb5752a8251f6a#fe8e82721583ce29accecbe800a46644
2026-12-11T19:30:32.8497524Z Created package revision 284ef992ba5b2e959f35360f85bac5e7
2026-12-11T19:30:32.8498558Z Full package reference: libevent/2.1.11@adguard/oss#45439965b7fda35209c2cb2577dc43ae:873fbeeea49a58a391e84cbd38d3ae4713998fe5#284ef992ba5b2e959f35360f85bac5e7
2026-12-11T19:30:37.2693263Z Created package revision 5bc5a9473217b74b312f6e52cd44bd5d
2026-12-11T19:30:37.2694481Z Full package reference: ngtcp2/1.22.1@adguard/oss#198f107a2e694ab16fd51e1033da0f0b:873fbeeea49a58a391e84cbd38d3ae4713998fe5#5bc5a9473217b74b312f6e52cd44bd5d
2026-12-11T19:30:40.0833900Z Created package revision f82f508bbe6011684b62442e97dc5864
2026-12-11T19:30:40.0837878Z Full package reference: ldns/2021-03-29@adguard/oss#fd1352e56cca9b0313c7f006f663e053:83bf03527f3daf5e40943a89adccaf11d4134055#f82f508bbe6011684b62442e97dc5864
2026-12-11T19:30:59.3292785Z Created package revision 86892733d869de3225137ff4accbf81c
2026-12-11T19:30:59.3293839Z Full package reference: native_libs_common/8.2.1@adguard/oss#918dec258614765223adc6b50e9e09ed:0cc58ae2f420c02da11c6448aa52a99790f556a5#86892733d869de3225137ff4accbf81c
2026-12-11T19:32:02.3617780Z Created package revision fcd0d237bc517b81cc67f707c636ed9d
2026-12-11T19:32:02.3618861Z Full package reference: dns-libs/2.11.0-alpha.2@adguard/oss#9466ff1be94fd7253a7a32eec5616d2c:3dca1e8f052fa0f29177236dca4699dad002d404#fcd0d237bc517b81cc67f707c636ed9d
2026-12-11T19:32:02.5370520Z PASS 25 exact unique packages and locked graph topology
2026-12-11T19:35:15.0879369Z 100% tests passed, 0 tests failed out of 33
2026-12-11T19:36:00.9484833Z component registry: SHA256 mismatch: /home/runner/work/_temp/r2/trusttunnel_client-hytr-1.3.0-r2-aarch64
2026-12-11T19:36:00.9600258Z HISTORICAL_BYTES_DIFFER_UNAPPROVED
2026-12-11T19:36:12.1067715Z PASS 25 exact unique packages and locked graph topology
2026-12-11T19:39:17.8583408Z 100% tests passed, 0 tests failed out of 33
2026-12-11T19:39:17.9831823Z NEW_FROZEN_PROCESS_BYTES_DIFFER
2026-12-11T19:39:29.1967866Z SHA256 digest of uploaded artifact zip is deb7258f04eb5a0a9dc6c750b86fa85fb30126a219983ebce47c170aeb01befa
2026-12-11T19:39:29.5937622Z Artifact r2-reconstruction-aarch64-not-for-production.zip successfully finalized. Artifact ID 16561144749
2026-12-11T19:39:29.5939254Z Artifact r2-reconstruction-aarch64-not-for-production has been successfully uploaded! Final size is 322110840 bytes. Artifact ID is 16561144749
```

## Independently downloaded final archives

Both complete ZIPs were downloaded and their SHA256 matched the CI digests. Each of the two binary members and the Conan cache archive was streamed through SHA256 locally; the internal checksums matched. Build and replay identity JSON are byte-identical and resolved-refs.json/replay-refs.json are byte-identical on each architecture. This isolates remaining reproducibility work without claiming its cause.

| Architecture | Initial candidate SHA256 | Replay SHA256 | Conan cache SHA256 | Build identity |
|---|---|---|---|---|
| x86_64 | 7920bce20bef3f38e40603e0f60359ead2ef49f49bdbdcf82ad5f6211adcb35e | f4a52ed8fdfd3fb7d3bc00d568cbe537f56502d05317887191b99ea06369dcb8 | e382ea6153748ac812884937d3f60483f7383691ff5dcfe747580b6f6a5759dc | 5201d62c8664762bf9153e5031a777fbad84869ea989eecdf2f2d0acd8b38cab |
| aarch64 | 10f8d42103257ee093b43133b2ce69eb0e4dec45929418cb7513719eb85c84eb | 260ecc7ee87f94c1d20784b98f577f2659676bc4010501afe4b3b203dec6bcb4 | 35f251e539a50d199950e113874f63f88f9e4f9bdf6a40c27964327a6ca7f50c | 52fd5392792c43ef8ec21881d8d85f4959bb2b4da0c24fc5743c09597c9e8520 |

These are diagnostic-only, not new approved digests. B2 remains OPEN/FAIL. The 322 MB ZIPs remain available as CI artifacts with retention noted above; verified downloaded copies can be archived outside Git. No further B2 investigation is required for C/D.


## B2 FINAL PASS — 2026-12-13

Exact tested recipe a4c80a6d2284dd84291b2995c73e7c031ba85022, [run 49130806303](https://github.com/fLex0id/HyTr/actions/runs/49130806303), 3/3 SUCCESS. Native jobs 151133222594 (x86_64), 151133222599 (aarch64). Two separately clean offline source trees and restored caches in separate network namespaces, same paths, exact graph of 25 packages, identical compile/link command files and environment, 33/33 tests per build. Whole unstripped ELF cmp PASS on each architecture. Initial acquisition build is not a comparator.

| Arch | Artifact id | ZIP SHA256 | Both offline ELF SHA256 | Bytes |
|---|---|---|---|---|
| x86_64 | 16682734848 | e1d357482d939e4bca06c0ee9cde3dea401545137e5541912ef512b1130162d2 | 535a3f3f7aa67d2b29f718417f3cc59f37032498fe3c5284ea5018bf96b48029 | 120106016 |
| aarch64 | 16683494549 | c86fce15daba1425f73185642d97db429473556d4e7f44faa16d6b93a826e588 | 486747186640c458ebf6aa225cd5baaebd467145bf58cf7f7b5f19d7754ce80b | 119153680 |

Independently downloaded both ZIP archives; verified actual ZIP SHA256, every resolved-input digest, source archive manifests, acquisition and both offline binary manifests, cache SHA, exact identity/refs/compile/link/environment equality, and streamed whole binary byte comparison. All PASS. Both offline historical comparisons: HISTORICAL_BYTES_DIFFER_UNAPPROVED. No approval or promotion of these rebuilt assets. Approved r2 and components.lock.json remain unchanged.

Build identity x86_64 9dcb38330ea1c39fb773cef26fd089fdc682dd7cc93a785821933f88c7b89c76; aarch64 c37164697b91c1a1a37920508f8d1546b1d95bb60d20823eb0127918134e1768. Exact restored cache SHA256 x86_64 25f15abdd004d56df9de72107948ee35f125eea58f96dc106074c306603c3f74; aarch64 fe7ab58204ac3600763d659cbf62e239805b8a64fc282956192fcc533f6f2359. Source snapshots (both): client f031e095ee3027906271360e74b7be70fda7bc3495f95b3d5089c373a9503796; native b6dfb7c4e96081b096caab1e2ead4154aeb1ad51464f11cd91a48cc496315008; DNS 6469b5f264e40a428ea31d2e18ea07e250e4c23ec73c994e16e8669372fcb3d4. Hosted images ubuntu24/20261129.29.1 and ubuntu24-arm64/20261207.207.1. Source /home/runner/work/HyTr/HyTr/upstream; cache /home/runner/work/_temp/r2/conan2; LC_ALL=C, TZ=UTC, SOURCE_DATE_EPOCH=1795103134, umask 0022. Exact tool inventory, wheel locks, provider, source archives, resolved cache/graph, commands and full binaries retained in CI artifacts (90 days); preserve offline copies before expiry. No permanent VM image was captured; reproducibility demonstrated for the controlled identical environment and dependency archive, not arbitrary future hosted images or historical full dependency rebuild. This is the owner-approved B2 gate. B2 CLOSED, proceed E. Historical byte identity remains unproven, not a blocking criterion under the approved comparison method.
