# Upstream MISP Docker review

## Summary

The scheduled upstream monitor detected lifecycle-sensitive changes in official `MISP/misp-docker` inputs or a new official MISP component release. Upstream commit movement without a watched-file, extracted-fact, or component-release change does not create a review.

Detected classes: **A+B+C**

Validation status: **review required / not validated**

## Lifecycle-manager context

- `VERSION` value: `1.4.1`
- Source commit at detection time: `37e4ddceeca04a55b82f2447b7a403938263cf90`

## Upstream

- Repository: `https://github.com/MISP/misp-docker.git`
- Ref: `master`
- Previous reviewed commit: `96e164e86d3ef1dd36797fc074b9e7e5544b3087`
- Current commit: `79320dd70f6e3e3de5c3ebd80d5211a4caef622d`
- Compare: https://github.com/MISP/misp-docker/compare/96e164e86d3ef1dd36797fc074b9e7e5544b3087...79320dd70f6e3e3de5c3ebd80d5211a4caef622d

## Detected changes

- **Class A** — Official component tag defaults changed.
- **Class A** — Official component release tags changed.
- **Class C** — Watched file changed: `template.env`
- **Class B** — Watched file changed: `docker-compose.yml`
- **Class B** — Watched file changed: `core/files/entrypoint.sh`
- **Class B** — Watched file changed: `core/files/configure_misp.sh`
- **Class B** — Watched file changed: `core/files/utilities.sh`
- **Class B** — Watched configuration tree changed: `core/files/etc/misp-docker/minimum_config.defaults.json`, `core/files/etc/misp-docker/minimum_config.envars.json`, `core/files/etc/misp-docker/proxy.envars.json`, `core/files/etc/misp-docker/s3.defaults.json`, `core/files/etc/misp-docker/s3.envars.json`
- **Class B** — Watched configuration tree changed: `core/files/etc/supervisor/conf.d/10-supervisor.conf`, `core/files/etc/supervisor/conf.d/10-supervisor.conf.kubernetes`, `core/files/etc/supervisor/conf.d/40-stunnel.conf`, `core/files/etc/supervisor/conf.d/50-workers.conf`, `core/files/etc/supervisor/conf.d/50-workers.conf.kubernetes`, `core/files/etc/supervisor/supervisord.conf`
- **Class B** — Watched configuration tree changed: `nginx/files/01-listen.sh`, `nginx/files/04-ssl.sh`
- **Class B** — Watched configuration tree changed: `guard/files/entrypoint.sh`
- **Class B** — Compose service definitions changed: `db`, `mail`, `misp-core`, `misp-core-init`, `misp-guard`, `misp-modules`, `redis`
- **Class B** — Compose interpolation-key inventory changed.
- **Class B** — Compose interpolation required/default operator contract changed.
- **Class C** — `template.env` active/commented key inventory changed.
- **Class C** — Operator guidance changed: `Authentication`, `Getting Started`, `Production`

## Component tags

| Component | Previous | Current |
|---|---:|---:|
| `CORE_TAG` | `v2.5.48` | `v3.0.0` |
| `MODULES_TAG` | `v3.0.10` | `v3.1.7` |
| `GUARD_TAG` | `v1.2` | `v1.4.1` |

## Latest official component releases

| Component | Official Docker default | Latest official release | Adopted by Docker default? |
|---|---:|---:|---|
| `CORE_TAG` | `v3.0.0` | `v3.0.0` | yes |
| `MODULES_TAG` | `v3.1.7` | `v3.1.7` | yes |
| `GUARD_TAG` | `v1.4.1` | `v1.4.1` | yes |

A component release that is not yet adopted by official MISP Docker is a review signal, not an instruction to validate or support a speculative combination.

## Structured deltas

- Compose services added: `misp-core-init`
- Compose services removed: none
- Compose interpolation keys added: `AAD_AUTH_PROPERTY_NAME`, `BACKGROUND_JOBS_REDIS_DATABASE`, `BACKGROUND_JOBS_REDIS_NAMESPACE`, `GUARD_PASSWORD`, `GUARD_USER`, `MISP_REDIS_DATABASE`, `OIDC_UPDATE_USER_ROLE`, `PHP_REDIS_SESSION_PREFIX`, `S3_REGION`, `ZEROMQ_REDIS_DATABASE`
- Compose interpolation keys removed: `CORE_FLAVOR`, `MODULES_FLAVOR`, `PHP_SESSION_COOKIE_SECURE`
- Active template.env keys added: `PYPI_SETUPTOOLS_VERSION`, `PYPI_SUPERVISOR_VERSION`
- Active template.env keys removed: none
- Commented template.env keys added: `AAD_AUTH_PROPERTY_NAME`, `BACKGROUND_JOBS_REDIS_DATABASE`, `BACKGROUND_JOBS_REDIS_NAMESPACE`, `GUARD_PASSWORD`, `GUARD_USER`, `MISP_REDIS_DATABASE`, `OIDC_UPDATE_USER_ROLE`, `PHP_REDIS_SESSION_PREFIX`, `S3_REGION`, `ZEROMQ_REDIS_DATABASE`
- Commented template.env keys removed: `CORE_FLAVOR`, `MODULES_FLAVOR`, `PHP_SESSION_COOKIE_SECURE`, `PYPI_SETUPTOOLS_VERSION`, `PYPI_SUPERVISOR_VERSION`

## Classification

- **A:** an official component release or component/runtime image tag default changed.
- **B:** Compose structure or runtime/configuration behavior changed, including service blocks, ports, volumes, dependencies, profiles, healthchecks, entrypoint/configuration scripts, or critical/minimum environment definitions.
- **C:** template environment inventory or selected operator guidance changed.

## Review checklist

- [ ] Inspect the upstream compare link; hashes and extracted facts summarize drift but do not replace review.
- [ ] Check upstream component tag changes and release notes.
- [ ] Check whether each new component release is adopted by official MISP Docker before choosing a validation combination.
- [ ] Check Compose service names, image expressions, ports, volumes, dependencies, profiles, healthchecks, and interpolation variables.
- [ ] Check new, removed, or changed required/default variables in `template.env` and the critical/minimum environment definitions.
- [ ] Check entrypoint, configuration, migration, startup, and readiness behavior.
- [ ] Check install, production, backup/restore, troubleshooting, and versioning guidance.
- [ ] Decide whether manager code, docs, or validation changes are needed.
- [ ] Run repository validation before merge.
- [ ] Run compatibility validation for the affected manager release/ref and official MISP component set when runtime or component behavior is affected.
- [ ] Update compatibility docs only after the documented compatibility scenarios pass.

## Compatibility note

This upstream-review report is a drift-detection prompt, not compatibility proof by itself. A listed manager release/ref and component set becomes **validated compatible** only after the documented compatibility scenarios pass and [public compatibility evidence](../../docs/compatibility.md) is updated.

## Validation command

```bash
python3 scripts/check-upstream-misp-docker.py --check
```
