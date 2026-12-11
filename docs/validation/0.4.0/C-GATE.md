# Global C acceptance — PASS

## Final C7 and global C gate — PASS

Final exact runtime revision e9960e10215880f34e407f1f3854a787ad6bd60d. [Full CI 48872232464](https://github.com/fLex0id/HyTr/actions/runs/48872232464) 8/8 PASS. Focused CI 48872232489 PASS (11 CLI, 51 contracts, 66 PTY, independent clean canonical-only assembly, exact lock and installer). Link completed the full real transport matrix, concurrent TCP SHA256 transfers, UDP echo, restart without direct fallback, IPv6/Dual Stack, and both mixed official/q2048 upgrade orders. Candidate packaging completed and checked both tested SHA manifests. ZIP digests of the Direct and Link archives are independently recorded, not assumed equal; package validation binds the extracted manifests. No runtime differences between tested revision and documentation checkpoint 837ea3f2e5cd8701de7441f4765d36e0382abe8b.

| Job | Result | ID |
|---|---|---|
| Reuse immutable verified TTClient r2 (aarch64) | PASS | 150291664923 |
| Reuse immutable published q2048 binaries | PASS | 150291665555 |
| preflight | PASS | 150291665595 |
| Reuse immutable verified TTClient r2 (x86_64) | PASS | 150291665753 |
| hysteria-arm-smoke | PASS | 150291765895 |
| integration (link) | PASS | 150291852648 |
| integration (direct) | PASS | 150291852736 |
| candidate | PASS | 150303134228 |

Artifacts:
- tested-installer-link: 16570255146, sha256:ef1fc5b76cf82d14788e745a26508756362b5bf348813e41a00589693dd8833e
- hytr-0.3.6-candidate-not-for-production: 16569333921, sha256:87d80de3e49fc539cb017196ef754b317ab6bcef022954aaaf7a4b90d8f9b128
- hytr-patched-client-x86_64: 16568640092, sha256:57256d854fea591fa3eb0a243b1da7702eb6f7c9100083888f49c22a18b23c67
- tested-installer-direct: 16568236934, sha256:3012600896a0ba17d0be9b923ebba6b33936271bd1d644f70269fb0df79246e5
- hytr-patched-client-aarch64: 16567223142, sha256:a1819502fceb16963e93f6e9945ba650e4e9d89ef73c6cdbf6792a4e13a725fc
- verified-hysteria-q2048: 16567064178, sha256:f8d7447485d37eba7b46fa23dd45a24644b9619ecc5456484fe17c931d41d6ea

Selected package evidence:
```text
2026-12-11T21:05:30.4555410Z - tested-installer-link (ID: 16570255146, Size: 427, Expected Digest: sha256:ef1fc5b76cf82d14788e745a26508756362b5bf348813e41a00589693dd8833e)
2026-12-11T21:05:31.1781098Z - tested-installer-direct (ID: 16568236934, Size: 427, Expected Digest: sha256:3012600896a0ba17d0be9b923ebba6b33936271bd1d644f70269fb0df79246e5)
2026-12-11T21:05:31.5709767Z [36;1msha256sum -c tested/link/tested-hytr.sha256[0m
2026-12-11T21:05:31.5710437Z [36;1msha256sum -c tested/direct/tested-hytr.sha256[0m
2026-12-11T21:05:31.5711103Z [36;1msha256sum -c tested/link/tested-lock.sha256[0m
2026-12-11T21:05:31.5711923Z [36;1msha256sum -c tested/direct/tested-lock.sha256[0m
2026-12-11T21:05:31.6836017Z trusttunnel_client-hytr-1.3.0-r2-x86_64: OK
2026-12-11T21:05:31.7819777Z trusttunnel_client-hytr-1.3.0-r2-aarch64: OK
2026-12-11T21:05:31.8832523Z hysteria-q2048-amd64: OK
2026-12-11T21:05:31.9014238Z hysteria-q2048-arm64: OK
2026-12-11T21:05:32.0728134Z HYTR built: /home/runner/work/HyTr/HyTr/dist/hytr.sh 6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff
2026-12-11T21:05:32.0843889Z dist/hytr.sh: OK
2026-12-11T21:05:32.0875967Z dist/hytr.sh: OK
2026-12-11T21:05:32.0904845Z components.lock.json: OK
2026-12-11T21:05:32.0932875Z components.lock.json: OK
2026-12-11T21:05:32.1110980Z components.lock.json: OK
2026-12-11T21:05:40.1344887Z SHA256 digest of uploaded artifact zip is 87d80de3e49fc539cb017196ef754b317ab6bcef022954aaaf7a4b90d8f9b128
2026-12-11T21:05:40.5628569Z Artifact hytr-0.3.6-candidate-not-for-production.zip successfully finalized. Artifact ID 16569333921
2026-12-11T21:05:40.5630413Z Artifact hytr-0.3.6-candidate-not-for-production has been successfully uploaded! Final size is 91951532 bytes. Artifact ID is 16569333921
```

Installer SHA256 remains 6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff; lock SHA256 26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53. C1–C7 accepted, global C PASS. D1 authorized by owner; functional equivalence and deterministic assembly replace mandatory whole-installer byte identity for D, with immutable baseline fixtures and approved component hashes retained. No release, no main merge, B2 remains open.
