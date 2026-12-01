from pathlib import Path
import json
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class StaticRepoTests(unittest.TestCase):
    def test_no_runtime_env_committed(self):
        self.assertFalse((ROOT / '.env').exists())
        self.assertFalse((ROOT / '.installer-state.json').exists())

    def test_lifecycle_directory_is_canonical_and_installer_wrappers_remain_compatible(self):
        lifecycle_scripts = {p.name for p in (ROOT / 'lifecycle').glob('*.sh')}
        installer_wrappers = {p.name for p in (ROOT / 'installer').glob('*.sh')}
        self.assertEqual(lifecycle_scripts, installer_wrappers)
        self.assertIn('install.sh', lifecycle_scripts)
        for name in lifecycle_scripts:
            wrapper = (ROOT / 'installer' / name).read_text()
            self.assertIn(f'exec "$PROJECT_ROOT/lifecycle/{name}" "$@"', wrapper)
        manifest = (ROOT / 'operator-bundle-files.txt').read_text()
        self.assertIn('lifecycle/install.sh', manifest)
        self.assertIn('installer/install.sh', manifest)
        readme = (ROOT / 'README.md').read_text()
        self.assertIn('./lifecycle/install.sh', readme)
        self.assertNotIn('./installer/install.sh', readme)
        shell_docs = (ROOT / 'docs' / 'shell-scripts.md').read_text()
        self.assertIn('`lifecycle/` directory contains Bash helpers', shell_docs)
        self.assertIn('./lifecycle/install.sh', shell_docs)
        changelog = (ROOT / 'CHANGELOG.md').read_text()
        self.assertIn('Rename the canonical operator command directory from `installer/` to `lifecycle/`', changelog)

    def test_scripts_are_bash_strict(self):
        for p in (ROOT / 'lifecycle').glob('*.sh'):
            text = p.read_text()
            self.assertTrue(text.startswith('#!/usr/bin/env bash'), p)
            self.assertIn('set -euo pipefail', text, p)

    def test_main_scripts_have_help_and_version(self):
        for name in ['install.sh', 'update.sh', 'backup.sh', 'restore.sh', 'doctor.sh', 'status.sh', 'healthcheck.sh', 'admin-credentials.sh', 'login-check.sh', 'sos-report.sh', 'plan-nginx-migration.sh', 'migrate-nginx.sh', 'get-current-misp-versions.sh', 'reset-installation.sh']:
            script = ROOT / 'lifecycle' / name
            help_text = subprocess.check_output([str(script), '--help'], text=True, cwd=ROOT)
            self.assertIn('Usage:', help_text, name)
            version_text = subprocess.check_output([str(script), '--version'], text=True, cwd=ROOT).strip()
            self.assertRegex(version_text, r'^misp-docker-lifecycle-manager \d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?')

    def test_version_files_are_consistent(self):
        version = (ROOT / 'VERSION').read_text().strip()
        self.assertRegex(version, r'^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$')
        self.assertIn(f'Current `VERSION` value on `main`: `{version}`', (ROOT / 'README.md').read_text())
        self.assertIn(f'## [{version}]', (ROOT / 'CHANGELOG.md').read_text())

    def test_redis_password_url_safe_generation(self):
        text = (ROOT / 'lifecycle' / 'generate-env.sh').read_text()
        self.assertIn('MYSQL_PASSWORD_VALUE="$(random_hex 32)"', text)
        self.assertIn('MYSQL_ROOT_PASSWORD_VALUE="$(random_hex 32)"', text)
        self.assertIn('alphanumeric-only', text)
        self.assertIn('REDIS_PASSWORD_VALUE="$(random_hex 32)"', text)
        self.assertIn('session.save_path', text)

    def test_direct_qa_rejects_loopback_base_url(self):
        lib = (ROOT / 'lifecycle' / 'lib.sh').read_text()
        install = (ROOT / 'lifecycle' / 'install.sh').read_text()
        generate = (ROOT / 'lifecycle' / 'generate-env.sh').read_text()
        self.assertIn('validate_public_base_url()', lib)
        self.assertIn('localhost would redirect browsers back to their own machine', lib)
        self.assertIn('ip.is_loopback', lib)
        self.assertIn('validate_public_base_url "$BASE_URL" "$EXPOSURE"', install)
        self.assertIn('validate_public_base_url "$BASE_URL" "$EXPOSURE"', generate)

    def test_no_private_lab_markers(self):
        markers = [
            '10' + '.0.',
            '10' + '.1.',
            '172' + '.16.',
            '172' + '.31.',
            '192' + '.168.',
            '.loc' + '.internal',
            '/home/' + 'hermes',
            'TOKEN_' + 'SECRET',
            'PRIVATE_' + 'KEY',
            'BEGIN ' + 'OPENSSH ' + 'PRIVATE KEY',
        ]
        for p in ROOT.rglob('*'):
            if '.git' in p.parts or '__pycache__' in p.parts or p.suffix == '.pyc' or not p.is_file():
                continue
            text = p.read_text(errors='ignore')
            for marker in markers:
                self.assertNotIn(marker, text, f'{marker} leaked in {p}')

    def test_install_runs_db_updates_before_doctor(self):
        text = (ROOT / 'lifecycle' / 'install.sh').read_text()
        self.assertLess(text.index('wait_for_misp_frontend'), text.index('run_misp_db_updates'))
        self.assertLess(text.index('run_misp_db_updates'), text.index('wait_for_misp_live_marker'))
        self.assertLess(text.index('wait_for_misp_live_marker'), text.index('doctor.sh'))
        self.assertIn('Credentials helper: sudo ./lifecycle/admin-credentials.sh --install-dir $INSTALL_DIR', text)
        self.assertLess(text.index('Admin password: stored'), text.index('Credentials helper:'))
        update = (ROOT / 'lifecycle' / 'update.sh').read_text()
        self.assertLess(update.index('run_misp_db_updates'), update.index('wait_for_misp_live_marker'))
        self.assertLess(update.index('wait_for_misp_live_marker'), update.index('doctor.sh'))
        lib = (ROOT / 'lifecycle' / 'lib.sh').read_text()
        self.assertIn('./Console/cake Admin runUpdates', lib)
        self.assertIn('MISP database update attempt', lib)
        self.assertIn('attempts="${2:-90}"', lib)
        self.assertIn('first-start initialization may still be running', lib)
        self.assertIn("SHOW TABLES LIKE", lib)
        self.assertIn('wait_for_misp_live_marker()', lib)
        self.assertIn('MISP is now live. Users can now log in.', lib)

    def test_compose_wrapper_suppresses_optional_variable_noise(self):
        lib = (ROOT / 'lifecycle' / 'lib.sh').read_text()
        self.assertIn('braced_pattern', lib)
        self.assertIn('plain_pattern', lib)
        self.assertIn('vars_seen - env_keys', lib)
        self.assertIn('env_args+=("$var_name=")', lib)
        self.assertIn('env "${env_args[@]}" docker compose', lib)

    def test_misp_image_tags_are_deterministic_by_default(self):
        lib = (ROOT / 'lifecycle' / 'lib.sh').read_text()
        update = (ROOT / 'lifecycle' / 'update.sh').read_text()
        generate = (ROOT / 'lifecycle' / 'generate-env.sh').read_text()
        versions = (ROOT / 'lifecycle' / 'get-current-misp-versions.sh').read_text()
        self.assertIn('sync_misp_image_tags()', lib)
        self.assertIn('CORE_RUNNING_TAG', lib)
        self.assertIn('MODULES_RUNNING_TAG', lib)
        self.assertIn('GUARD_RUNNING_TAG', lib)
        self.assertIn('IMAGE_TRACK="version-tags"', update)
        self.assertIn('sync_misp_image_tags "$INSTALL_DIR" "$IMAGE_TRACK"', update)
        self.assertIn('--core-tag', update)
        self.assertIn('--modules-tag', update)
        self.assertIn('--guard-tag', update)
        self.assertIn('--core-tag', (ROOT / 'lifecycle' / 'install.sh').read_text())
        self.assertIn('sync_misp_image_tags "$INSTALL_DIR" version-tags', generate)
        self.assertIn('MISP Docker component versions', versions)
        self.assertIn('Install dir:     not provided; local columns are omitted', versions)

    def test_prepare_host_retries_package_manager_operations(self):
        text = (ROOT / 'lifecycle' / 'prepare-host-rocky.sh').read_text()
        self.assertIn('retry_cmd 3 15', text)
        self.assertIn('download.docker.com', text)
        self.assertIn('docker-ce', text)

    def test_clone_paths_document_git_as_a_bootstrap_prerequisite(self):
        readme = (ROOT / 'README.md').read_text()
        getting_started = (ROOT / 'docs' / 'getting-started.md').read_text()
        self.assertIn('sudo dnf install -y git', readme)
        self.assertIn('sudo dnf install -y git', getting_started)
        self.assertLess(readme.index('sudo dnf install -y git'), readme.index('git clone'))
        self.assertLess(getting_started.index('sudo dnf install -y git'), getting_started.index('git clone'))

    def test_remote_proxy_bind_and_firewall_ownership_are_documented(self):
        readme = (ROOT / 'README.md').read_text()
        getting_started = (ROOT / 'docs' / 'getting-started.md').read_text()
        deployment = (ROOT / 'docs' / 'production-deployment.md').read_text()
        shell_docs = (ROOT / 'docs' / 'shell-scripts.md').read_text()
        install = (ROOT / 'lifecycle' / 'install.sh').read_text()
        for text in (readme, getting_started, deployment):
            self.assertIn('does not modify the host firewall', text.lower())
        self.assertIn('--proxy-bind-address', install)
        self.assertIn('--proxy-bind-address', shell_docs)
        self.assertIn('--proxy-bind-address 0.0.0.0', deployment)
        self.assertIn('DOCKER-USER', deployment)
        self.assertIn('--ctorigdstport 8443', deployment)
        self.assertIn('--ctstate NEW', deployment)
        self.assertIn('-s 203.0.113.10/32', deployment)
        self.assertIn('ordinary host-zone input rules', deployment)
        self.assertIn('Do not add unrestricted public port rules', deployment)
        self.assertIn('127.0.0.1:8443', deployment)

    def test_prepare_host_docker_group_is_explicit_opt_in(self):
        text = (ROOT / 'lifecycle' / 'prepare-host-rocky.sh').read_text()
        self.assertIn('ADD_CURRENT_USER_TO_DOCKER_GROUP="false"', text)
        self.assertIn('--add-current-user-to-docker-group', text)
        self.assertIn('Docker group membership is root-equivalent', text)
        self.assertIn('safer by default', text)
        self.assertIn('usermod -aG docker', text)

    def test_admin_credentials_helper_is_safe_by_default(self):
        text = (ROOT / 'lifecycle' / 'admin-credentials.sh').read_text()
        self.assertIn('--show-password', text)
        self.assertIn('ADMIN_PASSWORD=(hidden', text)
        self.assertIn('Use --show-password only on a trusted', text)

    def test_login_check_does_not_print_password(self):
        text = (ROOT / 'lifecycle' / 'login-check.sh').read_text()
        self.assertIn('HTTPCookieProcessor', text)
        self.assertIn('csrf_marker', text)
        self.assertIn('invalid_credentials_marker', text)
        self.assertIn('It never prints the password', text)
        self.assertIn('users/logout', text)
        self.assertIn('logout_attempted', text)
        self.assertIn('--machine-readable', text)
        self.assertIn('--ai-output', text)
        self.assertIn('MISP Web UI login check failed.', text)
        self.assertIn('invalid-credentials-or-not-ready', text)
        self.assertIn('print_machine(result)', text)
        self.assertIn("ssl.create_default_context()", text)
        self.assertIn("--insecure", text)
        self.assertIn("authenticated_session_marker", text)
        self.assertIn("'/users/logout'", text)
        self.assertIn("Login form redirected to a different origin", text)
        self.assertIn("failure_result", text)
        self.assertIn("tls-verification-failed", text)
        self.assertIn("cross-origin-redirect", text)
        self.assertNotIn("ctx = ssl.create_default_context() if strict_tls else", text)
        healthcheck = (ROOT / 'lifecycle' / 'healthcheck.sh').read_text()
        self.assertIn("values = {}", healthcheck)
        self.assertIn("explicit insecure transport", healthcheck)
        self.assertIn("failed without recognized machine-readable output", healthcheck)

    def test_reset_installation_has_safety_guards(self):
        text = (ROOT / 'lifecycle' / 'reset-installation.sh').read_text()
        self.assertIn('Dry-run only', text)
        self.assertIn('Are you sure you want to delete everything', text)
        self.assertIn('Type DELETE to continue', text)
        self.assertIn('down --volumes --remove-orphans', text)
        self.assertIn('Refusing unsafe --install-dir', text)
        self.assertIn('does not contain expected MISP lifecycle manager markers', text)
        self.assertIn('misp-docker-lifecycle-manager', text)
        self.assertIn('Docker Engine itself is not removed', text)

    def test_reset_refuses_unmarked_directory_even_with_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'not-a-misp-install'
            target.mkdir()
            result = subprocess.run(
                [str(ROOT / 'lifecycle' / 'reset-installation.sh'), '--install-dir', str(target), '--yes', '--force'],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(target.exists())
            self.assertIn('expected MISP lifecycle manager markers', result.stderr)

    def test_base_url_is_not_embedded_in_python_source(self):
        install = (ROOT / 'lifecycle' / 'install.sh').read_text()
        doctor = (ROOT / 'lifecycle' / 'doctor.sh').read_text()
        lib = (ROOT / 'lifecycle' / 'lib.sh').read_text()
        self.assertNotIn("urlparse('$BASE_URL')", install)
        self.assertNotIn("urlparse('$BASE_URL')", doctor)
        self.assertIn('url_hostname "$BASE_URL"', install)
        self.assertIn('url_hostname "$BASE_URL"', doctor)
        self.assertIn('python3 - "$base_url" "$fallback" <<\'PY\'', lib)

    def test_malicious_base_url_is_rejected(self):
        payload = "https://example.com').hostname);print('INJECTED');#"
        result = subprocess.run(
            ['bash', '-lc', f'source lifecycle/lib.sh; validate_public_base_url {payload!r} reverse-proxy'],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('INJECTED', result.stdout)

    def test_doctor_uses_structured_healthcheck_without_predictable_tmp_file(self):
        text = (ROOT / 'lifecycle' / 'doctor.sh').read_text()
        self.assertNotIn('/tmp/misp-heartbeat.json', text)
        self.assertIn('"$SCRIPT_DIR/healthcheck.sh"', text)
        self.assertNotIn('curl -ks https://localhost/users/heartbeat', text)

    def test_backup_and_schema_checks_avoid_password_argv(self):
        backup = (ROOT / 'lifecycle' / 'backup.sh').read_text()
        lib = (ROOT / 'lifecycle' / 'lib.sh').read_text()
        for text in [backup, lib]:
            self.assertIn('--defaults-extra-file="$cfg"', text)
            self.assertNotIn('-p"$MYSQL_PASSWORD"', text)
            self.assertNotIn('-p$MYSQL_PASSWORD', text)

    def test_backup_uses_restrictive_permissions(self):
        text = (ROOT / 'lifecycle' / 'backup.sh').read_text()
        self.assertIn('umask 077', text)
        self.assertIn('chmod 700 "$out"', text)
        self.assertIn('misp-config.tar.gz', text)
        self.assertIn('chmod 600 "$out/misp.sql" "$out/misp-host-data.tar.gz" "$out/misp-config.tar.gz"', text)
        self.assertIn('sha256sum misp.sql misp-host-data.tar.gz misp-config.tar.gz > SHA256SUMS', text)

    def test_restore_has_destructive_safety_and_imports_backup(self):
        text = (ROOT / 'lifecycle' / 'restore.sh').read_text()
        self.assertIn('--backup-dir', text)
        self.assertIn('Dry-run only', text)
        self.assertIn('Type RESTORE to continue', text)
        self.assertIn('validate-backup.py', text)
        self.assertIn('tar --no-same-owner --no-same-permissions -C "$INSTALL_DIR" -xzf "$BACKUP_DIR/misp-config.tar.gz"', text)
        self.assertIn('sudo tar -C "$INSTALL_DIR" -xzf "$BACKUP_DIR/misp-host-data.tar.gz"', text)
        self.assertNotIn('sudo tar --no-same-owner', text)
        self.assertIn('write_state "$INSTALL_DIR/.installer-state.json"', text)
        self.assertIn('misp-config.tar.gz', text)
        self.assertIn('misp-host-data.tar.gz', text)
        self.assertIn('misp.sql', text)
        self.assertIn('down --volumes --remove-orphans', text)
        self.assertIn('mariadb --defaults-extra-file="$cfg" "$MYSQL_DATABASE"', text)
        self.assertIn('wait_for_misp_live_marker', text)

    def test_update_allows_external_backup_root_for_restore_based_rollback(self):
        text = (ROOT / 'lifecycle' / 'update.sh').read_text()
        self.assertIn('--backup-root', text)
        self.assertIn('backup_args=(--install-dir "$INSTALL_DIR")', text)
        self.assertIn('backup_args+=(--backup-root "$BACKUP_ROOT")', text)
        self.assertIn('"$SCRIPT_DIR/backup.sh" "${backup_args[@]}"', text)
        self.assertIn('write_state "$state_file"', text)
        self.assertIn('new_commit="$(git -C "$INSTALL_DIR" rev-parse HEAD)"', text)

    def test_temp_checkout_cleanup_trap_expands_tmpdir(self):
        text = (ROOT / 'lifecycle' / 'get-current-misp-versions.sh').read_text()
        self.assertIn("trap 'rm -rf \"$TMPDIR\"' EXIT", text)
        self.assertNotIn("trap 'rm -rf \\\"$TMPDIR\\\"' EXIT", text)

    def test_gitignore_covers_sensitive_backup_artifacts(self):
        text = (ROOT / '.gitignore').read_text()
        for pattern in ['*.sql', '*.sql.gz', 'SHA256SUMS', 'misp-backup-*/']:
            self.assertIn(pattern, text)

    def test_upstream_monitoring_artifacts_exist(self):
        self.assertTrue((ROOT / 'scripts' / 'check-upstream-misp-docker.py').exists())
        self.assertTrue((ROOT / 'scripts' / 'validate-upstream-misp-docker-publication.py').exists())
        self.assertTrue((ROOT / '.github' / 'workflows' / 'upstream-misp-docker-watch.yml').exists())
        self.assertTrue((ROOT / '.upstream' / 'misp-docker.lock.json').exists())
        monitor = (ROOT / 'scripts' / 'check-upstream-misp-docker.py').read_text()
        self.assertIn('template.env', monitor)
        self.assertIn('docker-compose.yml', monitor)
        self.assertIn('core/files/entrypoint.sh', monitor)
        self.assertIn('core/files/entrypoint_nginx.sh', monitor)
        self.assertIn('core/files/utilities.sh', monitor)
        self.assertIn('core/files/etc/misp-docker', monitor)
        self.assertIn('core/files/etc/supervisor', monitor)
        self.assertIn('core/files/etc/nginx', monitor)
        self.assertIn('nginx/files', monitor)
        self.assertIn('guard/files', monitor)
        self.assertIn('WATCHED_TREE_CLASSES', monitor)
        self.assertIn('README_SECTIONS', monitor)
        self.assertIn('service_block_hashes', monitor)
        self.assertIn('template_env_keys', monitor)
        self.assertIn('Upstream commit movement alone is informational and intentionally not drift', monitor)
        self.assertIn('CORE_TAG', monitor)
        self.assertIn('MODULES_TAG', monitor)
        self.assertIn('GUARD_TAG', monitor)

    def test_upstream_monitoring_workflow_actions_are_sha_pinned(self):
        text = (ROOT / '.github' / 'workflows' / 'upstream-misp-docker-watch.yml').read_text()
        self.assertIn('uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1', text)
        self.assertIn('uses: actions/upload-artifact@043fb46d1a93c77aae656e7c1c64a875d1fc6a0a', text)
        self.assertIn('uses: actions/download-artifact@3e5f45b2cfb9172054b4087a40e8e0b5a5461e7c', text)
        self.assertIn('uses: peter-evans/create-pull-request@5f6978faf089d4d20b00c7766989d076bb2fc7f1', text)
        self.assertNotIn('uses: actions/checkout@v', text)
        self.assertNotIn('uses: actions/upload-artifact@v', text)
        self.assertNotIn('uses: actions/download-artifact@v', text)
        self.assertNotIn('uses: peter-evans/create-pull-request@v', text)

    def test_upstream_watch_handles_blocked_pr_creation_and_prompts_compatibility_validation(self):
        workflow = (ROOT / '.github' / 'workflows' / 'upstream-misp-docker-watch.yml').read_text()
        self.assertIn('continue-on-error: true', workflow)
        self.assertIn('timeout-minutes: 10', workflow)
        self.assertIn('group: upstream-misp-docker-review', workflow)
        self.assertIn('python3 -m unittest tests.test_upstream_watcher tests.test_upstream_publication', workflow)
        self.assertIn('Report manual PR fallback', workflow)
        self.assertIn("steps.create-pr.outputs.pull-request-number == ''", workflow)
        self.assertIn('Upstream drift detected but no pull request number was returned', workflow)
        self.assertIn('exit 1', workflow)
        self.assertIn('pull/new/automation/upstream-misp-docker-review', workflow)
        script = (ROOT / 'scripts' / 'check-upstream-misp-docker.py').read_text()
        maintainer = (ROOT / 'docs' / 'maintainer-workflow.md').read_text()
        self.assertIn('Run compatibility validation for the affected manager release/ref', script)
        self.assertIn('validated compatible', script)
        self.assertIn('[public compatibility evidence](../../docs/compatibility.md)', script)
        self.assertIn('A pushed review branch without an open PR still means upstream drift exists', maintainer)

    def test_upstream_watch_separates_read_only_collection_from_write_publication(self):
        workflow = (ROOT / '.github' / 'workflows' / 'upstream-misp-docker-watch.yml').read_text()
        validator = (ROOT / 'scripts' / 'validate-upstream-misp-docker-publication.py').read_text()

        self.assertIn('permissions: {}', workflow)
        self.assertRegex(workflow, r'(?s)collect-upstream:.*?permissions:\n      contents: read')
        self.assertRegex(workflow, r'(?s)publish-upstream-review:.*?permissions:\n      contents: write\n      pull-requests: write')
        collector = workflow.split('  publish-upstream-review:', 1)[0]
        publisher = workflow.split('  publish-upstream-review:', 1)[1]
        self.assertNotIn('create-pull-request', collector)
        self.assertNotIn('contents: write', collector)
        self.assertIn('needs: collect-upstream', publisher)
        self.assertIn("github.repository == 'Tuxmint-Open-Source/misp-docker-lifecycle-manager'", publisher)
        self.assertIn("github.ref == 'refs/heads/main'", publisher)
        self.assertIn("github.event_name == 'schedule' || github.event_name == 'workflow_dispatch'", publisher)
        self.assertNotIn('pull_request_target', workflow)
        self.assertEqual(workflow.count('persist-credentials: false'), 2)
        self.assertEqual(workflow.count('ref: ${{ github.sha }}'), 2)
        self.assertIn('upstream-publication-${{ github.run_id }}-${{ github.run_attempt }}', workflow)
        self.assertIn('retention-days: 1', workflow)
        self.assertIn('if-no-files-found: error', workflow)
        self.assertIn('base: main', workflow)
        self.assertLess(workflow.index('Validate publication boundary'), workflow.index('Create upstream review PR'))
        self.assertIn('EXPECTED_KEYS', validator)
        self.assertIn('candidate report does not match recomputed public report', validator)
        self.assertIn('Only the two fixed destination paths are written', validator)

    def test_operator_bundle_release_asset_workflow_is_guarded(self):
        workflow = (ROOT / '.github' / 'workflows' / 'operator-bundle-release-assets.yml').read_text()
        release_docs = (ROOT / 'docs' / 'release' / 'release-process.md').read_text()
        bundle_docs = (ROOT / 'docs' / 'operator-bundle.md').read_text()

        self.assertIn('name: Operator bundle release assets', workflow)
        self.assertIn('permissions: {}', workflow)
        self.assertRegex(workflow, r'(?s)build-operator-bundle:.*?permissions:\n      contents: read')
        self.assertRegex(workflow, r'(?s)validate-operator-bundle-transfer:.*?permissions:\n      contents: read')
        self.assertRegex(workflow, r'(?s)publish-release-assets:.*?permissions:\n      contents: write')
        builder = workflow.split('  publish-release-assets:', 1)[0]
        publisher = workflow.split('  publish-release-assets:', 1)[1]
        self.assertNotIn('gh release upload', builder)
        self.assertNotIn('contents: write', builder)
        self.assertIn('needs: validate-operator-bundle-transfer', publisher)
        self.assertIn("github.repository == 'Tuxmint-Open-Source/misp-docker-lifecycle-manager'", publisher)
        self.assertIn("github.event_name == 'release'", publisher)
        self.assertIn("inputs.dry_run == false", publisher)
        self.assertIn('workflow_dispatch:', workflow)
        self.assertIn('dry_run:', workflow)
        self.assertIn('default: HEAD', workflow)
        self.assertIn('allow_non_tag=true', workflow)
        self.assertIn('INPUT_DRY_RUN', workflow)
        self.assertIn('pull_request:', workflow)
        self.assertIn('retention-days: 1', workflow)
        self.assertIn('if-no-files-found: error', workflow)
        self.assertIn('python3 -m unittest tests.test_operator_bundle', workflow)
        self.assertIn('sha256sum --check ./*.sha256', workflow)
        self.assertIn('name: Validate operator bundle artifact transfer', workflow)
        self.assertIn('sha256sum --check ./*.tar.gz.sha256', workflow)
        self.assertIn('sha256sum --check "misp-docker-lifecycle-manager-${TAG}.tar.gz.sha256"', workflow)
        self.assertIn('uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1', workflow)
        self.assertIn('uses: actions/upload-artifact@043fb46d1a93c77aae656e7c1c64a875d1fc6a0a', workflow)
        self.assertIn('uses: actions/download-artifact@3e5f45b2cfb9172054b4087a40e8e0b5a5461e7c', workflow)
        self.assertNotIn('uses: actions/checkout@v', workflow)
        self.assertNotIn('uses: actions/upload-artifact@v', workflow)
        self.assertNotIn('uses: actions/download-artifact@v', workflow)
        self.assertIn('misp-docker-lifecycle-manager-${TAG}.tar.gz', workflow)
        self.assertIn('misp-docker-lifecycle-manager-${TAG}.tar.gz.sha256', workflow)
        self.assertIn('release assets require an immutable vX.Y.Z tag', workflow)
        self.assertIn('read-only job', release_docs)
        self.assertIn('release-write permissions only in the', release_docs)
        self.assertIn('workflow dry runs', bundle_docs)
        self.assertIn('For supported operator installs', bundle_docs)
        self.assertIn('checksummed operator bundle from the same GitHub Release', bundle_docs)

    def test_upstream_input_policy_separates_mutable_refs_from_validation_identity(self):
        policy = (ROOT / 'docs' / 'upstream-inputs.md').read_text()
        versioning = (ROOT / 'docs' / 'versioning.md').read_text()
        upgrade = (ROOT / 'docs' / 'upgrade-path.md').read_text()
        docs_index = (ROOT / 'docs' / 'README.md').read_text()
        contributor_path = (ROOT / 'docs' / 'contribute-and-maintain.md').read_text()
        readme = (ROOT / 'README.md').read_text()
        qa = (ROOT / 'QA.md').read_text()
        changelog = (ROOT / 'CHANGELOG.md').read_text()

        self.assertIn('Immutable upstream Git and container input policy', policy)
        self.assertIn('Discovery reference', policy)
        self.assertIn('Development reference', policy)
        self.assertIn('Release identity', policy)
        self.assertIn('Upstream Git identity', policy)
        self.assertIn('Component identity', policy)
        self.assertIn('Container image digest', policy)
        self.assertIn('Mutable upstream branches are allowed for discovery and normal update workflows', policy)
        self.assertIn('must not be presented as immutable compatibility evidence', policy)
        self.assertIn('Runtime `latest` image tracking is a convenience mode', policy)
        self.assertIn('The watcher must not create a compatibility claim', policy)
        self.assertIn('Adopting digest-pinned images requires a separate implementation decision', policy)
        self.assertIn('Until then, validated compatibility is expressed through official component tags plus the exact manager release/ref', policy)
        self.assertIn('does not fork, vendor, or rewrite upstream source trees', policy)
        self.assertIn('[Upstream input policy](upstream-inputs.md)', versioning)
        self.assertIn('[Upstream input policy](upstream-inputs.md)', upgrade)
        self.assertIn('[upstream input policy](upstream-inputs.md)', contributor_path)
        self.assertIn('contribute-and-maintain.md', docs_index)
        self.assertIn('mutable upstream branches are review inputs, not immutable compatibility evidence', qa)
        self.assertIn('Document the immutable upstream Git and container input policy', changelog)

    def test_release_integrity_policy_documents_current_controls_and_deferrals(self):
        policy = (ROOT / 'docs' / 'release' / 'integrity-and-provenance.md').read_text()
        release = (ROOT / 'docs' / 'release' / 'release-process.md').read_text()
        docs_index = (ROOT / 'docs' / 'README.md').read_text()
        contributor_path = (ROOT / 'docs' / 'contribute-and-maintain.md').read_text()
        bundle_docs = (ROOT / 'docs' / 'operator-bundle.md').read_text()
        qa = (ROOT / 'QA.md').read_text()
        changelog = (ROOT / 'CHANGELOG.md').read_text()

        self.assertIn('Release integrity and provenance policy', policy)
        self.assertIn('Companion SHA-256 files', policy)
        self.assertIn('Signed Git tags | Deferred', policy)
        self.assertIn('Signed release assets | Deferred', policy)
        self.assertIn('SBOMs | Deferred', policy)
        self.assertIn('Build provenance or attestations | Deferred', policy)
        self.assertIn('OCI image digests for upstream MISP containers | Deferred to the upstream-input policy', policy)
        self.assertIn('Deferred means not implemented and not claimed', policy)
        self.assertIn('Do not pipe downloaded release assets directly into a shell', policy)
        self.assertIn('sha256sum --check misp-docker-lifecycle-manager-vX.Y.Z.tar.gz.sha256', policy)
        self.assertIn('checksum', policy)
        self.assertIn('corruption', policy)
        self.assertIn('A checksum-verified artifact is only described as validated compatible after', policy)
        self.assertIn('manager release/ref × official MISP Docker component set = validation status', policy)
        self.assertIn('Release integrity and deferred provenance controls are documented in [Release integrity and provenance policy](integrity-and-provenance.md)', release)
        self.assertIn('[Release integrity and provenance](release/integrity-and-provenance.md)', contributor_path)
        self.assertIn('contribute-and-maintain.md', docs_index)
        self.assertIn('[release integrity and provenance policy](release/integrity-and-provenance.md)', bundle_docs)
        self.assertIn('Do **not** pipe downloaded release assets directly into a shell', bundle_docs)
        self.assertIn('tar -tzf misp-docker-lifecycle-manager-vX.Y.Z.tar.gz', bundle_docs)
        self.assertIn('checksums are documented as corruption/mismatch detection', qa)
        self.assertIn('Document the release integrity and provenance policy', changelog)

    def test_release_docs_require_exact_tag_compatibility_validation(self):
        release = (ROOT / 'docs' / 'release' / 'release-process.md').read_text()
        versioning = (ROOT / 'docs' / 'versioning.md').read_text()
        qa = (ROOT / 'QA.md').read_text()
        readiness = (ROOT / 'docs' / 'production-readiness.md').read_text()
        support = (ROOT / 'docs' / 'support-matrix.md').read_text()
        deployment = (ROOT / 'docs' / 'production-deployment.md').read_text()
        security = (ROOT / 'docs' / 'security.md').read_text()
        backup_restore = (ROOT / 'docs' / 'backup-restore-and-rollback.md').read_text()
        compat_report = (ROOT / 'docs' / 'validation' / 'compatibility-v0.3.3-misp-core-v2.5.43.md').read_text()

        self.assertIn('Run the compatibility validation harness against the exact tag', release)
        self.assertIn('Mark the release/component pair **validated compatible** only after the exact tag passes', release)
        self.assertIn('validate the immutable Git tag, not just `main` or a release branch', versioning)
        self.assertIn('compatibility claims are based on the immutable release tag', qa)
        self.assertIn('release/component pairs are marked **validated compatible** only after the documented compatibility scenarios pass', qa)
        self.assertIn('Current stable-release status', readiness)
        self.assertIn('Backup, restore, and rollback | ✅ `v1.4.1` exact-tag and published-artifact evidence', readiness)
        self.assertIn('Browser-facing login | ✅ `v1.4.1` exact-tag and published-artifact evidence', readiness)
        self.assertIn('No-lock-in Compose operation | ✅ `v1.4.1` exact-tag and published-artifact evidence', readiness)
        self.assertIn('`v1.4.1` release-validation state', readiness)
        self.assertIn('`v1.4.0` release-validation state', readiness)
        self.assertIn('`v1.3.1` release-validation state', readiness)
        self.assertIn('Latest published manager release | `v1.4.1`', readiness)
        self.assertNotIn('Next manager release', readiness)
        self.assertIn('`v1.3.0` release-validation state', readiness)
        self.assertIn('`v1.2.0` release-validation state', readiness)
        self.assertIn('`v1.1.0` release-validation state', readiness)
        self.assertIn('Its immutable tag passed the full release suite', readiness)
        self.assertIn('healthy-path execution, `OK` mapping, and performance-data ingestion through Nagios XI', readiness)
        self.assertIn('Native non-OK transitions, recovery, notifications, and the other named monitoring platforms remain unvalidated', readiness)
        self.assertIn('single-server Docker', support)
        self.assertIn('Explicit non-goals', support)
        self.assertIn('Post-install verification', deployment)
        self.assertIn('No-lock-in operation', deployment)
        self.assertIn('documented stable release scope', deployment)
        self.assertIn('Use the update helper from a known validated manager release', deployment)
        self.assertIn('`v1.4.1` is the latest published and latest validated-compatible release', deployment)
        self.assertIn('The immutable `v1.4.1` tag and published operator-bundle artifact passed', deployment)
        self.assertIn('--core-tag v2.5.45', deployment)
        self.assertIn('--modules-tag v3.0.9', deployment)
        self.assertIn('--guard-tag v1.2', deployment)
        self.assertNotIn('--core-tag v2.5.43', deployment)
        self.assertIn('No-lock-in behavior passed exact-tag and published-artifact validation for `v1.4.1`', deployment)
        self.assertIn('The `--proxy-bind-address` option is available in `v1.4.0` and is not available in `v1.3.1`', deployment)
        self.assertIn('Secret handling', security)
        self.assertIn('Docker privilege model', security)
        self.assertIn('Restore procedure', backup_restore)
        self.assertIn('Restore-based rollback after failed update', backup_restore)
        self.assertIn('misp-config.tar.gz', backup_restore)
        self.assertIn('restore.sh', backup_restore)
        self.assertNotIn('current `main` at PR #22 validation time', (ROOT / 'docs' / 'compatibility.md').read_text())
        self.assertNotIn('current `main` at PR #22 validation time', (ROOT / 'docs' / 'validation' / 'matrix.md').read_text())
        self.assertNotIn('1.0.0-rc.2', (ROOT / '.github' / 'ISSUE_TEMPLATE' / 'bug_report.yml').read_text())
        self.assertNotIn('1.0.0-rc.2', (ROOT / 'docs' / 'sos-report.md').read_text())
        self.assertNotIn('being prepared as `v0.3.3`', compat_report)
        self.assertNotIn('Publish a patch release from the validated `main` line', compat_report)

        current_docs = {
            'README.md': (ROOT / 'README.md').read_text(),
            'docs/README.md': (ROOT / 'docs' / 'README.md').read_text(),
            'docs/production-readiness.md': readiness,
            'docs/production-deployment.md': deployment,
            'docs/security.md': security,
            'docs/support-matrix.md': support,
        }
        stale_current_state_phrases = [
            'first release-candidate test',
            'Current release-candidate status',
            'What must be true before `v1.0.0`',
            'Required validation before `v1.0.0`',
            'Before removing the public production warning',
            'intended first production-ready deployment shape',
            'release-candidate validation set',
            'support scope intended for the first production-ready major release',
        ]
        for path, content in current_docs.items():
            for phrase in stale_current_state_phrases:
                self.assertNotIn(phrase, content, f'{path} still presents the stable release as future work')

    def test_documentation_red_line_entry_points_exist(self):
        config = (ROOT / 'mkdocs.yml').read_text()
        docs_readme = (ROOT / 'docs' / 'README.md').read_text()
        contributor_path = (ROOT / 'docs' / 'contribute-and-maintain.md').read_text()
        getting_started = (ROOT / 'docs' / 'getting-started.md').read_text()
        operator = (ROOT / 'docs' / 'operator-guide.md').read_text()
        troubleshooting = (ROOT / 'docs' / 'troubleshooting.md').read_text()
        readme = (ROOT / 'README.md').read_text()
        channels = json.loads((ROOT / '.release-channels.json').read_text())

        for path in [
            'docs/README.md',
            'docs/getting-started.md',
            'docs/operator-guide.md',
            'docs/support-matrix.md',
            'docs/production-deployment.md',
            'docs/backup-restore-and-rollback.md',
            'docs/compatibility.md',
            'docs/troubleshooting.md',
        ]:
            self.assertIn(path, readme)

        self.assertIn('What do you want to do?', docs_readme)
        self.assertIn('| I want to… | Start here | Continue with |', docs_readme)
        for task in [
            'Evaluate support',
            'Install for the first time',
            'Operate or update MISP',
            'Back up or recover',
            'Deploy securely',
            'Troubleshoot or report a problem',
            'Inspect compatibility evidence',
        ]:
            self.assertIn(task, docs_readme)
        self.assertNotIn('## Documentation types', docs_readme)
        self.assertNotIn('## Common contributor/maintainer tasks', docs_readme)
        self.assertIn('getting-started.md', docs_readme)
        self.assertIn('operator-guide.md', docs_readme)
        self.assertIn('support-matrix.md', docs_readme)
        self.assertIn('contribute-and-maintain.md', docs_readme)
        self.assertIn('project-origin-and-transparency.md', docs_readme)
        self.assertIn('misp-docker-lifecycle-manager.readthedocs.io/en/latest/', docs_readme)
        self.assertIn('Hosted release-tag pages begin with releases that include the MkDocs/Read the Docs foundation', docs_readme)
        self.assertIn('use the repository tag for their version-correct documentation', docs_readme)
        self.assertIn('Do not move or rewrite old release tags to make hosted pages build', docs_readme)
        self.assertIn('RTD `latest` remains the default hosted version until a post-foundation release tag is active, built, and verified as `stable`', docs_readme)
        self.assertIn('`v1.4.1` is the latest published and latest validated-compatible release', docs_readme)
        self.assertIn('The current validated tuple is manager `v1.4.1`', docs_readme)
        self.assertIn('maintainer-workflow.md', contributor_path)
        self.assertIn('release/release-process.md', contributor_path)
        self.assertIn('validation/compatibility-v1.4.1-misp-core-v2.5.45.md', contributor_path)
        self.assertNotIn('validation/compatibility-v1.4.0-misp-core-v2.5.44.md', contributor_path)
        self.assertIn('compatibility.md', docs_readme)

        self.assertIn('| I want to… | Read this |', readme)
        self.assertIn('choose the right path', readme)
        self.assertIn('misp-docker-lifecycle-manager.readthedocs.io', readme)
        self.assertIn('https://misp-docker-lifecycle-manager.readthedocs.io/', readme)
        self.assertIn('The hosted `latest` documentation renders the current `main` branch', readme)
        self.assertIn('Older release tags before the MkDocs/Read the Docs foundation', readme)
        self.assertIn('Do not move or rewrite old release tags to make hosted pages build', readme)
        self.assertIn('Keep the hosted project root on `latest` until a post-foundation release tag is active, built, and verified as the RTD `stable` version', readme)
        self.assertIn('contribute or maintain the project', readme)
        self.assertIn('docs/project-origin-and-transparency.md', readme)
        self.assertLess(len(readme.splitlines()), 130)
        self.assertLess(len(docs_readme.splitlines()), 80)
        task_nav = [
            'Evaluate support:',
            'Install:',
            'Operate and update:',
            'Back up and recover:',
            'Deploy securely:',
            'Troubleshoot and report:',
            'Contribute and maintain:',
        ]
        positions = [config.index(label) for label in task_nav]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('Contributor and maintainer path: contribute-and-maintain.md', config)
        self.assertIn('Project origin and transparency: project-origin-and-transparency.md', config)
        self.assertNotIn('\n  - Operations:', config)
        self.assertNotIn('\n  - Reference:', config)
        self.assertIn('Split the documentation entry path', (ROOT / 'CHANGELOG.md').read_text())

        self.assertIn('first successful path', getting_started)
        self.assertIn('## What this path does', getting_started)
        self.assertIn('## Supported shape before you run commands', getting_started)
        self.assertIn('## Install and verify', getting_started)
        self.assertIn('## Before production use', getting_started)
        self.assertLess(
            getting_started.index('## Supported shape before you run commands'),
            getting_started.index('git clone'),
        )
        self.assertLess(
            getting_started.index('Do not expose a deployment publicly'),
            getting_started.index('sudo ./lifecycle/install.sh'),
        )
        self.assertIn(f"git checkout {channels['latest_validated']}", getting_started)
        self.assertIn('doctor.sh', getting_started)
        self.assertIn('login-check.sh', getting_started)
        self.assertIn('backup.sh', getting_started)
        self.assertIn('Production deployment guide](production-deployment.md)', getting_started)
        self.assertIn('Backup, restore, and rollback](backup-restore-and-rollback.md)', getting_started)
        self.assertIn('The lifecycle manager does not modify the host firewall', getting_started)
        self.assertIn('do not switch to `direct-qa` for production exposure', getting_started)
        self.assertLess(len(getting_started.splitlines()), 180)

        self.assertIn('red line through the repository', operator)
        self.assertIn('## Day-2 task map', operator)
        self.assertIn('| I need to… | Use this section | Deep dive |', operator)
        for task in [
            'Confirm what is running',
            'Verify login/readiness',
            'Update safely',
            'Take a backup',
            'Restore or roll back',
            'Remove a managed install',
            'Investigate failures',
        ]:
            self.assertIn(task, operator)
        self.assertIn('Understand the model', operator)
        self.assertIn('Decide whether this fits your use case', operator)
        self.assertIn('Check status and versions', operator)
        self.assertIn('Update safely', operator)
        self.assertIn('Back up before risky changes', operator)
        self.assertIn('Restore and recover', operator)
        self.assertIn('manager release/ref × official MISP Docker component set = status', operator)
        self.assertIn('latest published and latest validated-compatible can differ', operator)
        self.assertIn('status.sh --install-dir /opt/misp-docker', operator)
        self.assertIn('update.sh --install-dir /opt/misp-docker', operator)
        self.assertIn('backup.sh', operator)
        self.assertIn('monitoring.md', operator)
        self.assertIn('troubleshooting.md', operator)
        self.assertLess(operator.index('## Day-2 task map'), operator.index('## 1. Understand the model'))
        self.assertLess(len(operator.splitlines()), 240)

        self.assertIn('## First triage path', troubleshooting)
        self.assertIn('| Step | What to check | Command or handoff |', troubleshooting)
        for task in [
            'Managed deployment health',
            'Login/readiness evidence',
            'Service/runtime state',
            'Current component context',
            'Public-safe report if still unclear',
        ]:
            self.assertIn(task, troubleshooting)
        self.assertIn('## Choose the matching symptom', troubleshooting)
        for symptom in [
            'Web UI login fails',
            'Installer reports database-update failure',
            'Compose output is noisy',
            'Browser redirects to localhost',
            'Monitoring reports warning/critical/unknown',
            'Backup, restore, or rollback fails',
        ]:
            self.assertIn(symptom, troubleshooting)
        self.assertIn('## Escalate or report safely', troubleshooting)
        self.assertIn('Anonymous SOS reports](sos-report.md)', troubleshooting)
        self.assertIn('[`SECURITY.md`](../SECURITY.md)', troubleshooting)
        self.assertIn('Backup, restore, and rollback](backup-restore-and-rollback.md)', troubleshooting)
        self.assertIn('login-check.sh --install-dir /opt/misp-docker --machine-readable', troubleshooting)
        self.assertLess(troubleshooting.index('## First triage path'), troubleshooting.index('## Cannot log in'))
        self.assertLess(len(troubleshooting.splitlines()), 230)

    def test_project_origin_and_transparency_policy_is_explicit(self):
        transparency = (ROOT / 'docs' / 'project-origin-and-transparency.md').read_text()
        readme = (ROOT / 'README.md').read_text()
        docs_readme = (ROOT / 'docs' / 'README.md').read_text()
        contributor_path = (ROOT / 'docs' / 'contribute-and-maintain.md').read_text()
        asset_license = (ROOT / 'ASSET-LICENSE.md').read_text()

        for text in (readme, docs_readme, transparency):
            self.assertIn('independent community project', text)
            self.assertIn('not part of, endorsed by, certified by, sponsored by, or supported by', text)
            self.assertIn('MISP project, CIRCL, or the upstream MISP maintainers', text)

        for phrase in [
            'uses the word **MISP** descriptively',
            'does not claim ownership of the MISP name',
            'does not use the upstream MISP logo',
            'does not vendor, fork, or rewrite MISP itself',
            'AI-assisted engineering under maintainer review',
            '[hermes-archham](https://github.com/hermes-archham)',
            'archham is the project maintainer',
            'AI assistance does not replace maintainership or validation',
            'Compatibility claims in this repository are based on exact release tags',
            'No dedicated public MISP trademark policy was found',
        ]:
            self.assertIn(phrase, transparency)

        forbidden_claims = [
            'official MISP software',
            'a MISP project release',
            'certified, endorsed, or supported by CIRCL',
            'a support contract or service-level agreement',
        ]
        for phrase in forbidden_claims:
            self.assertIn(phrase, transparency)

        self.assertIn('Project origin and transparency](project-origin-and-transparency.md)', contributor_path)
        self.assertIn('Relationship to MISP', asset_license)

    def test_hosted_documentation_uses_pinned_material_foundation(self):
        config = (ROOT / 'mkdocs.yml').read_text()
        requirements_text = (ROOT / 'docs' / 'requirements.txt').read_text()
        requirements_input = (ROOT / 'docs' / 'requirements.in').read_text()
        readthedocs = (ROOT / '.readthedocs.yaml').read_text()

        self.assertIn('theme:\n  name: material', config)
        self.assertIn('docs_dir: .generated-docs', config)
        self.assertRegex(requirements_text, r'(?m)^mkdocs==1\.6\.1 \\$')
        self.assertRegex(requirements_text, r'(?m)^mkdocs-material==9\.7\.7 \\$')
        self.assertIn('pip==25.3', requirements_input)
        self.assertIn('pip-tools==7.6.0', requirements_input)
        locked_packages = re.findall(r'^([a-z0-9-]+)==[^ ]+ \\$', requirements_text, re.MULTILINE)
        self.assertGreater(len(locked_packages), 20)
        self.assertNotRegex(requirements_text, r'(?m)^[a-z0-9-]+(?:~=|>=|<=|!=|>|<)')
        for package in locked_packages:
            block = requirements_text.split(f'{package}==', 1)[1].split('\n    # via', 1)[0]
            self.assertIn('--hash=sha256:', block, package)
        self.assertIn('configuration: mkdocs.yml', readthedocs)
        self.assertIn('requirements: docs/requirements.txt', readthedocs)
        self.assertIn('fail_on_warning: true', readthedocs)
        self.assertIn('python scripts/prepare-docs-tree.py', readthedocs)

        repository_gate = (
            ROOT / '.github' / 'workflows' / 'repository-gates.yml'
        ).read_text()
        self.assertIn(
            'python3 -m pip install --require-hashes -r docs/requirements.txt',
            repository_gate,
        )
        self.assertIn('python3 scripts/prepare-docs-tree.py', repository_gate)
        self.assertIn('mkdocs build --strict', repository_gate)

    def test_hosted_documentation_separates_current_and_archived_evidence(self):
        config = (ROOT / 'mkdocs.yml').read_text()
        docs_index = (ROOT / 'docs' / 'README.md').read_text()
        archive = (ROOT / 'docs' / 'validation' / 'README.md').read_text()
        bundle = (ROOT / 'docs' / 'operator-bundle.md').read_text()
        validation_dir = ROOT / 'docs' / 'validation'
        current_report = 'compatibility-v1.4.1-misp-core-v2.5.45.md'

        self.assertIn('- Operator bundle: operator-bundle.md', config)
        self.assertIn(
            f'- Current validation evidence: validation/{current_report}',
            config,
        )
        self.assertIn('- Evidence archive: validation/README.md', config)
        self.assertIn(f'validation/{current_report}', docs_index)
        self.assertIn('validation/README.md', docs_index)
        self.assertIn(f'validation/{current_report}', bundle)
        self.assertIn('latest validated-compatible release', archive)
        self.assertIn('`v1.4.1` with MISP core `v2.5.45`', archive)
        self.assertIn('`v1.4.1` with MISP core `v2.5.44`', archive)

        reports = {
            path.name
            for path in validation_dir.glob('*.md')
            if path.name not in {'README.md', 'matrix.md', current_report}
        }
        self.assertGreater(len(reports), 10)
        for report in reports:
            self.assertIn(f']({report})', archive, report)

        primary_nav = config.split('nav:', 1)[1].split('markdown_extensions:', 1)[0]
        for report in reports:
            self.assertNotIn(f'validation/{report}', primary_nav, report)

        self.assertIn('`v1.4.1` bundle passed', bundle)
        self.assertNotIn('cannot yet be recommended as validated', bundle)

    def test_hosted_documentation_renders_portable_diagrams_and_notices(self):
        config = (ROOT / 'mkdocs.yml').read_text()
        architecture = (ROOT / 'docs' / 'architecture.md').read_text()
        getting_started = (ROOT / 'docs' / 'getting-started.md').read_text()
        compatibility = (ROOT / 'docs' / 'compatibility.md').read_text()
        root_readme = (ROOT / 'README.md').read_text()
        monitoring = (ROOT / 'docs' / 'monitoring.md').read_text()

        self.assertIn('- pymdownx.superfences:', config)
        self.assertIn('- name: mermaid', config)
        self.assertIn('class: mermaid', config)
        self.assertIn(
            'format: !!python/name:pymdownx.superfences.fence_code_format',
            config,
        )
        self.assertIn('```mermaid', architecture)
        self.assertIn('> **Important**', getting_started)
        self.assertIn('> **Important**', compatibility)
        self.assertIn('> **Important — Release channels**', root_readme)
        self.assertNotIn('[!IMPORTANT]', getting_started)
        self.assertNotIn('[!IMPORTANT]', compatibility)
        self.assertNotIn('[!IMPORTANT]', root_readme)
        self.assertIn(
            '(shell-scripts.md#main-commands)',
            monitoring,
        )
        self.assertNotIn(
            '(shell-scripts.md#post-install-and-update-verification)',
            monitoring,
        )
        repository_gate = (
            ROOT / '.github' / 'workflows' / 'repository-gates.yml'
        ).read_text()
        self.assertIn('if path == Path("mkdocs.yml"):', repository_gate)
        self.assertIn('mkdocs build --strict', repository_gate)

    def test_project_identity_assets_are_licensed_and_integrated(self):
        import hashlib
        import struct

        config = (ROOT / 'mkdocs.yml').read_text()
        readme = (ROOT / 'README.md').read_text()
        docs_index = (ROOT / 'docs' / 'README.md').read_text()
        contributor_path = (ROOT / 'docs' / 'contribute-and-maintain.md').read_text()
        asset_license = (ROOT / 'ASSET-LICENSE.md').read_text()
        brand_docs = (ROOT / 'docs' / 'brand-assets.md').read_text()
        brand_css = (ROOT / 'docs' / 'assets' / 'stylesheets' / 'brand.css').read_text()
        asset_root = ROOT / 'docs' / 'assets' / 'brand'

        expected = {
            'misp-dlm-mark.svg':
                'f02f1b22488cbe8403fdde11c0b5e99fba40e6ef404c56a99ab55a0d357b67b7',
            'misp-dlm-favicon-32.svg':
                '9273556d7289fc59028c77f1e3875d1500c08b9338f22b727271474a8e374cc6',
            'png/misp-dlm-lockup-1408.png':
                '7c3ad531043f5b7716ac980934faced1b50d4408114750608fe1d06c3dd0c63f',
            'png/misp-dlm-lockup-light-1408.png':
                '252aac116d9ca6a4dfbfca82701ad9dfa56b760f1ac9d1c78f6951db295366c7',
            'png/misp-dlm-banner-1280.png':
                'aaf1a257b87195cfcef45644ed66c7ba60fdc9319590825d30a7f9683245c1ff',
        }
        for name, digest in expected.items():
            path = asset_root / name
            self.assertTrue(path.is_file(), name)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)

        for name, dimensions in {
            'png/misp-dlm-lockup-1408.png': (1408, 384),
            'png/misp-dlm-lockup-light-1408.png': (1408, 384),
            'png/misp-dlm-banner-1280.png': (1280, 640),
        }.items():
            data = (asset_root / name).read_bytes()
            self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
            self.assertEqual(struct.unpack('>II', data[16:24]), dimensions)

        for name in ['misp-dlm-mark.svg', 'misp-dlm-favicon-32.svg']:
            svg = (asset_root / name).read_text().lower()
            self.assertIn('<svg', svg)
            self.assertNotIn('<script', svg)
            self.assertNotIn('javascript:', svg)
            self.assertNotRegex(svg, r'(?:href|src)=["\']https?://')

        self.assertIn('logo: assets/brand/misp-dlm-mark.svg', config)
        self.assertIn('favicon: assets/brand/misp-dlm-favicon-32.svg', config)
        self.assertIn('media: "(prefers-color-scheme: light)"', config)
        self.assertIn('media: "(prefers-color-scheme: dark)"', config)
        self.assertIn('scheme: slate', config)
        self.assertIn('name: Switch to dark mode', config)
        self.assertIn('name: Switch to light mode', config)
        self.assertIn('- assets/stylesheets/brand.css', config)
        self.assertIn('- Brand assets: brand-assets.md', config)
        self.assertIn('prefers-color-scheme: dark', readme)
        self.assertIn('class="misp-dlm-readme-lockup"', readme)
        self.assertIn('misp-dlm-lockup-1408.png', readme)
        self.assertIn('misp-dlm-lockup-light-1408.png', readme)
        self.assertIn('[`ASSET-LICENSE.md`](ASSET-LICENSE.md)', readme)
        self.assertIn('[Brand assets](brand-assets.md)', contributor_path)
        self.assertIn('[asset license and usage notice](../ASSET-LICENSE.md)', contributor_path)
        self.assertIn('contribute-and-maintain.md', docs_index)

        self.assertIn('CC BY-ND 4.0', asset_license)
        self.assertIn('https://creativecommons.org/licenses/by-nd/4.0/', asset_license)
        self.assertIn('MISP Docker Lifecycle Manager project', asset_license)
        self.assertIn('generated with AI tooling', asset_license)
        self.assertIn(
            "does not change the repository's GPL-3.0 software license",
            asset_license,
        )
        self.assertIn('does not claim ownership of the **MISP** name', asset_license)
        self.assertIn('not represented as registered trademarks', asset_license)
        self.assertIn('CC BY-ND 4.0', brand_docs)
        self.assertIn('social preview', brand_docs)
        self.assertIn('[data-md-color-scheme="slate"]', brand_css)
        self.assertIn('misp-dlm-lockup-1408.png', brand_css)
        self.assertIn('misp-dlm-lockup-light-1408.png', brand_css)

    def test_documentation_cross_links_existing_major_pages(self):
        major_docs = [
            'architecture.md',
            'backup-restore-and-rollback.md',
            'compatibility.md',
            'monitoring.md',
            'operator-bundle.md',
            'production-deployment.md',
            'production-readiness.md',
            'security.md',
            'shell-scripts.md',
            'support-matrix.md',
            'troubleshooting.md',
            'upgrade-path.md',
            'versioning.md',
        ]
        for rel in major_docs:
            text = (ROOT / 'docs' / rel).read_text()
            self.assertIn('README.md', text, rel)
            self.assertRegex(text, r'## What to read next\n', rel)

        for rel in [
            'architecture.md',
            'backup-restore-and-rollback.md',
            'monitoring.md',
            'operator-bundle.md',
            'production-deployment.md',
            'production-readiness.md',
            'security.md',
            'support-matrix.md',
            'troubleshooting.md',
            'upgrade-path.md',
        ]:
            text = (ROOT / 'docs' / rel).read_text()
            self.assertIn('choose the user/operator', text, rel)

        maintainer = (ROOT / 'docs' / 'maintainer-workflow.md').read_text()
        self.assertIn('choose the contributor/maintainer path', maintainer)

        matrix = (ROOT / 'docs' / 'validation' / 'matrix.md').read_text()
        self.assertIn('## What to read next', matrix)
        self.assertIn('../README.md', matrix)
        release = (ROOT / 'docs' / 'release' / 'release-process.md').read_text()
        self.assertIn('## What to read next', release)
        self.assertIn('../README.md', release)

    def test_monitoring_contract_is_documented_and_healthcheck_command_matches_it(self):
        monitoring = (ROOT / 'docs' / 'monitoring.md').read_text()
        nagios_setup = (ROOT / 'docs' / 'nagios-xi-ncpa.md').read_text()
        readme = (ROOT / 'README.md').read_text()
        docs_index = (ROOT / 'docs' / 'README.md').read_text()
        contributor_path = (ROOT / 'docs' / 'contribute-and-maintain.md').read_text()
        operator = (ROOT / 'docs' / 'operator-guide.md').read_text()
        shell_docs = (ROOT / 'docs' / 'shell-scripts.md').read_text()
        readiness = (ROOT / 'docs' / 'production-readiness.md').read_text()
        changelog = (ROOT / 'CHANGELOG.md').read_text()
        healthcheck = (ROOT / 'lifecycle' / 'healthcheck.sh').read_text()

        self.assertIn('lifecycle/healthcheck.sh', monitoring)
        self.assertIn('--format text|json|nagios|checkmk|prometheus', monitoring)
        for code, status in [('0', 'OK'), ('1', 'WARNING'), ('2', 'CRITICAL'), ('3', 'UNKNOWN')]:
            self.assertIn(f'`{code}` | {status}', monitoring)
        self.assertIn('misp-docker-lifecycle-manager-health-v1', monitoring)
        self.assertIn('Zabbix', monitoring)
        self.assertIn('Checkmk', monitoring)
        self.assertIn('Nagios/Icinga', monitoring)
        self.assertIn('Prometheus text format', monitoring)
        self.assertIn('Do not expose hostnames, email addresses, install paths, backup names, URLs, or organisation names as metric labels.', monitoring)
        self.assertIn('docs/monitoring.md', readme)
        self.assertIn('monitoring.md', docs_index)
        self.assertIn('nagios-xi-ncpa.md', docs_index)
        self.assertIn('Nagios XI with NCPA: nagios-xi-ncpa.md', (ROOT / 'mkdocs.yml').read_text())
        self.assertIn('[Monitoring](monitoring.md)', operator)
        self.assertIn('[Monitoring](monitoring.md)', shell_docs)
        self.assertIn('Monitoring contract', readiness)
        self.assertIn('monitoring healthcheck contract', changelog)
        self.assertIn('STATUS_RANK', healthcheck)
        self.assertIn('misp-docker-lifecycle-manager-health-v1', healthcheck)
        self.assertIn('backup-freshness', healthcheck)
        self.assertIn('version-drift', healthcheck)
        self.assertIn('does not currently have dedicated Zabbix, Checkmk, Nagios/Icinga, or Prometheus server infrastructure', monitoring)
        self.assertIn('Nagios XI `2026R1.6.1`', monitoring)
        self.assertIn('NCPA `3.4.3-1`', monitoring)
        self.assertIn('Complete native status-transition and alerting validation', monitoring)
        self.assertIn('Nagios XI with NCPA setup guide', monitoring)
        self.assertIn('/usr/local/ncpa/plugins/check_misp_dlm', nagios_setup)
        self.assertIn('follow_symlinks = 0', nagios_setup)
        self.assertIn('plugin_timeout = 35', nagios_setup)
        self.assertIn('sudo visudo -cf /etc/sudoers.d/ncpa-misp-dlm', nagios_setup)
        self.assertIn('nagios ALL=(root) NOPASSWD:', nagios_setup)
        self.assertIn('sudo -u nagios /usr/local/ncpa/plugins/check_misp_dlm', nagios_setup)
        self.assertIn("-M 'plugins/check_misp_dlm'", nagios_setup)
        self.assertIn('Plugin Arguments | leave completely empty', nagios_setup)
        self.assertIn('Do not make the managed deployment', nagios_setup)
        self.assertIn('Do not disable SELinux', nagios_setup)
        self.assertNotIn('nagios ALL=(root) NOPASSWD: ALL', nagios_setup)
        self.assertIn('Not yet tested by this project', monitoring)
        self.assertIn('Community testing wanted', monitoring)
        self.assertIn('scripts/validate-healthcheck-output.py', monitoring)
        self.assertIn('monitoring-healthcheck-pr61.md', monitoring)
        self.assertIn('community testing issue #62', contributor_path)
        self.assertIn('Monitoring ingestion for Zabbix, Checkmk, Nagios/Icinga, and Prometheus remains community-testing work', contributor_path)
        self.assertIn('Monitoring integration contributions', (ROOT / 'CONTRIBUTING.md').read_text())
        validation_report = (ROOT / 'docs' / 'validation' / 'monitoring-healthcheck-pr61.md').read_text()
        self.assertIn('Stop only the `misp-core` service', validation_report)
        self.assertIn('did **not** use running Zabbix, Checkmk, Nagios/Icinga, or Prometheus servers', validation_report)
        self.assertIn('post-`v1.0.0` development commit', validation_report)
        self.assertIn('`promtool` was not installed', validation_report)
        self.assertIn('../monitoring.md#integration-validation-status', validation_report)
        nagios_report = (ROOT / 'docs' / 'validation' / 'nagios-xi-ncpa-v1.4.1.md').read_text()
        self.assertIn('MISP Docker Lifecycle Manager | `v1.4.1`', nagios_report)
        self.assertIn('Nagios XI | `2026R1.6.1`', nagios_report)
        self.assertIn('NCPA agent | `3.4.3-1` (`x86_64`)', nagios_report)
        self.assertIn('Plugin Arguments | empty', nagios_report)
        self.assertIn('did **not** deliberately exercise', nagios_report)
        self.assertIn('notification delivery or escalation', nagios_report)
        self.assertIn('[`CONTRIBUTING.md`](../CONTRIBUTING.md)', contributor_path)
        self.assertIn('community testing issue #62', contributor_path)

    def test_healthcheck_output_validator_accepts_unknown_contract(self):
        validator = ROOT / 'scripts' / 'validate-healthcheck-output.py'
        self.assertTrue(validator.exists())
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [
                    'python3', str(validator),
                    '--healthcheck', str(ROOT / 'lifecycle' / 'healthcheck.sh'),
                    '--install-dir', tmp,
                    '--expect-status', 'unknown',
                    '--timeout', '1',
                ],
                text=True,
                cwd=ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('healthcheck output validation passed', result.stdout)
            self.assertIn('formats=json,nagios,checkmk,prometheus', result.stdout)
            self.assertNotIn(str(Path(tmp).resolve()), result.stdout + result.stderr)

        invalid = subprocess.run(
            [
                'python3', str(validator),
                '--healthcheck', str(ROOT / 'lifecycle' / 'healthcheck.sh'),
                '--install-dir', '/tmp/not-a-misp-install',
                '--expect-status', 'unknown',
                '--insecure',
            ],
            text=True,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.assertEqual(invalid.returncode, 1)
        self.assertIn('--insecure requires --include-login', invalid.stderr)

    def test_healthcheck_outputs_stable_machine_formats_without_deployment(self):
        script = ROOT / 'lifecycle' / 'healthcheck.sh'
        with tempfile.TemporaryDirectory() as tmp:
            json_proc = subprocess.run(
                [str(script), '--install-dir', tmp, '--format', 'json', '--timeout', '1'],
                text=True,
                cwd=ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            self.assertEqual(json_proc.returncode, 3)
            import json
            data = json.loads(json_proc.stdout)
            self.assertEqual(data['schema'], 'misp-docker-lifecycle-manager-health-v1')
            self.assertEqual(data['status'], 'unknown')
            self.assertEqual(data['exit_code'], 3)
            self.assertEqual(data['checks'][0]['id'], 'preflight')
            serialized = json_proc.stdout + json_proc.stderr
            forbidden_markers = [
                'ADMIN_PASSWORD',
                'MYSQL_PASSWORD',
                '.installer-state.json',
                'misp-backup-',
                'BEGIN ' + 'OPENSSH ' + 'PRIVATE KEY',
            ]
            for forbidden in forbidden_markers:
                self.assertNotIn(forbidden, serialized)

            nagios = subprocess.run(
                [str(script), '--install-dir', tmp, '--format', 'nagios', '--timeout', '1'],
                text=True,
                cwd=ROOT,
                stdout=subprocess.PIPE,
            )
            self.assertEqual(nagios.returncode, 3)
            self.assertTrue(nagios.stdout.startswith('UNKNOWN - '))
            self.assertIn('| services_running=', nagios.stdout)

            checkmk = subprocess.run(
                [str(script), '--install-dir', tmp, '--format', 'checkmk', '--timeout', '1'],
                text=True,
                cwd=ROOT,
                stdout=subprocess.PIPE,
            )
            self.assertEqual(checkmk.returncode, 3)
            self.assertIn('"misp_lifecycle_health"', checkmk.stdout)

            prometheus = subprocess.run(
                [str(script), '--install-dir', tmp, '--format', 'prometheus', '--timeout', '1'],
                text=True,
                cwd=ROOT,
                stdout=subprocess.PIPE,
            )
            self.assertEqual(prometheus.returncode, 3)
            self.assertIn('misp_lifecycle_health_status 0', prometheus.stdout)

    def test_shell_scripts_reference_matches_current_command_surface(self):
        shell_docs = (ROOT / 'docs' / 'shell-scripts.md').read_text()
        agents = (ROOT / 'AGENTS.md').read_text()

        main_scripts = [
            'prepare-host-rocky.sh',
            'install.sh',
            'update.sh',
            'backup.sh',
            'restore.sh',
            'doctor.sh',
            'status.sh',
            'healthcheck.sh',
            'admin-credentials.sh',
            'login-check.sh',
            'get-current-misp-versions.sh',
            'reset-installation.sh',
        ]
        for script in main_scripts:
            self.assertIn(f'`{script}`', shell_docs)

        for helper in [
            'lib.sh',
            'fetch-upstream.sh',
            'generate-env.sh',
            'render-compose.sh',
            'bootstrap-tls.sh',
            'validate.sh',
            'up.sh',
            'down.sh',
            'pull.sh',
            'logs.sh',
        ]:
            self.assertIn(f'`{helper}`', shell_docs)

        for artifact in ['misp.sql', 'misp-host-data.tar.gz', 'misp-config.tar.gz', 'SHA256SUMS']:
            self.assertIn(artifact, shell_docs)

        self.assertIn('Destructive commands', shell_docs)
        self.assertIn('DELETE', shell_docs)
        self.assertIn('RESTORE', shell_docs)
        self.assertIn('--machine-readable', shell_docs)
        self.assertIn('--show-password', shell_docs)
        self.assertIn('not a second supported user journey', shell_docs)
        self.assertIn('standalone `--help`/`--version` output', shell_docs)
        self.assertIn('expect a prepared install directory', shell_docs)
        self.assertIn('choose the user/operator path', shell_docs)
        self.assertIn('production-oriented lifecycle manager', agents)
        self.assertIn('documentation map split into user/operator and contributor/maintainer paths', agents)
        self.assertIn('command reference and the boundary between operator-facing commands and helper/wrapper scripts', agents)
        self.assertIn('release artifact integrity and deferred provenance controls', agents)
        self.assertIn('upstream Git/component/container input identity policy', agents)
        self.assertNotIn('production-oriented lifecycle/overlay', agents)

    def test_community_health_files_exist_and_are_public_safe(self):
        files = [
            'CODE_OF_CONDUCT.md',
            'CONTRIBUTING.md',
            '.github/PULL_REQUEST_TEMPLATE.md',
            '.github/ISSUE_TEMPLATE/bug_report.yml',
            '.github/ISSUE_TEMPLATE/feature_request.yml',
            '.github/ISSUE_TEMPLATE/documentation.yml',
            '.github/ISSUE_TEMPLATE/config.yml',
        ]
        for rel in files:
            path = ROOT / rel
            self.assertTrue(path.exists(), rel)
            text = path.read_text()
            self.assertTrue(
                'misp-docker-lifecycle-manager' in text.lower()
                or 'misp docker lifecycle manager' in text.lower(),
                rel,
            )
            self.assertNotIn('loc' + '.internal', text)
            self.assertNotIn('192' + '.168.', text)
            self.assertNotIn('/home/' + 'hermes', text)

        contributing = (ROOT / 'CONTRIBUTING.md').read_text()
        self.assertIn('Public-safety rule', contributing)
        self.assertIn('python3 -m unittest discover -s tests', contributing)
        self.assertIn('validated compatible', contributing)
        self.assertIn('CODE_OF_CONDUCT.md', contributing)

        pr_template = (ROOT / '.github' / 'PULL_REQUEST_TEMPLATE.md').read_text()
        self.assertIn('Public-safety checklist', pr_template)
        self.assertIn('Runtime impact', pr_template)
        self.assertIn('Compatibility impact', pr_template)
        self.assertIn('for f in lifecycle/*.sh installer/*.sh', pr_template)

        bug_template = (ROOT / '.github' / 'ISSUE_TEMPLATE' / 'bug_report.yml').read_text()
        self.assertIn('If this may be a security vulnerability', bug_template)
        self.assertIn('Public-safety confirmation', bug_template)
        self.assertIn('Anonymous SOS report', bug_template)
        self.assertIn('v1.4.0, v1.3.1, or commit SHA', bug_template)
        self.assertIn('docs/sos-report.md', bug_template)
        self.assertIn('./lifecycle/install.sh --version', bug_template)
        self.assertIn('sudo ./lifecycle/install.sh', bug_template)
        self.assertNotIn('./installer/install.sh', bug_template)

        config = (ROOT / '.github' / 'ISSUE_TEMPLATE' / 'config.yml').read_text()
        self.assertIn('blank_issues_enabled: false', config)
        self.assertIn('/security/policy', config)

    def test_security_policy_exists_and_guides_private_reporting(self):
        security = (ROOT / 'SECURITY.md').read_text()
        readme = (ROOT / 'README.md').read_text()
        contributing = (ROOT / 'CONTRIBUTING.md').read_text()
        docs_security = (ROOT / 'docs' / 'security.md').read_text()

        self.assertIn('Supported versions', security)
        self.assertIn('`v1.4.1` | Current published and latest validated-compatible release', security)
        self.assertIn('`v1.4.0` | Previous stable release with retained compatibility evidence', security)
        self.assertIn('`v1.3.1` | Previous stable release with retained compatibility evidence', security)
        self.assertIn('`v1.3.0` | Previous stable release with retained compatibility evidence', security)
        self.assertIn('`v1.2.0` | Previous stable release with retained compatibility evidence', security)
        self.assertIn('`v1.1.0` | Previous stable release with retained compatibility evidence', security)
        self.assertIn('`v1.0.0` | Previous stable release with retained historical compatibility evidence', security)
        self.assertIn('Release candidates and pre-`v1.0.0` tags | Historical and unsupported for routine fixes', security)
        self.assertNotIn('This project is still pre-`v1.0.0`', security)
        self.assertIn('best effort, with no service-level agreement', security)
        self.assertIn('/security/advisories/new', security)
        self.assertIn('Do **not** open a public issue for security vulnerabilities', security)
        self.assertIn('command injection', security)
        self.assertIn('secret', security.lower())
        self.assertIn('reset, restore, update, or rollback behavior', security)
        self.assertIn('Coordinated disclosure', security)
        self.assertIn('[REDACTED]', security)
        self.assertIn('SECURITY.md', readme)
        self.assertIn('SECURITY.md', contributing)
        self.assertIn('../SECURITY.md', docs_security)

    def test_dependency_and_code_scanning_automation_is_configured(self):
        dependabot = (ROOT / '.github' / 'dependabot.yml').read_text()
        codeql = (ROOT / '.github' / 'workflows' / 'codeql.yml').read_text()
        shellcheck = (ROOT / '.github' / 'workflows' / 'shellcheck.yml').read_text()

        self.assertIn('package-ecosystem: "github-actions"', dependabot)
        self.assertIn('interval: "weekly"', dependabot)
        self.assertIn('open-pull-requests-limit: 3', dependabot)
        self.assertIn('area: github-actions', dependabot)

        self.assertIn('name: CodeQL', codeql)
        self.assertIn('languages: python', codeql)
        self.assertIn('queries: security-extended', codeql)
        self.assertIn('security-events: write', codeql)
        self.assertIn('actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1', codeql)
        self.assertIn('github/codeql-action/init@2892aa5e19bbd11bc0cff5427e3b750a04d9e3c2', codeql)
        self.assertIn('github/codeql-action/analyze@2892aa5e19bbd11bc0cff5427e3b750a04d9e3c2', codeql)
        self.assertIn('github/codeql-action@v4', codeql)
        self.assertNotIn('@v3', codeql)

        dependabot = (ROOT / '.github' / 'dependabot.yml').read_text()
        self.assertIn('workflow-bootstrap-actions:', dependabot)
        self.assertIn('"actions/checkout"', dependabot)
        self.assertIn('"actions/setup-python"', dependabot)
        self.assertIn('artifact-actions:', dependabot)
        self.assertIn('"actions/upload-artifact"', dependabot)
        self.assertIn('"actions/download-artifact"', dependabot)
        self.assertIn('codeql-actions:', dependabot)
        self.assertIn('"github/codeql-action/*"', dependabot)

        self.assertIn('name: ShellCheck', shellcheck)
        self.assertIn('permissions:\n  contents: read', shellcheck)
        self.assertIn('persist-credentials: false', shellcheck)
        self.assertEqual(shellcheck.count('- ".github/scripts/run-shellcheck.sh"'), 2)
        self.assertIn('run: .github/scripts/run-shellcheck.sh', shellcheck)
        self.assertNotIn('ludeeus/action-shellcheck', shellcheck)

        runner = (ROOT / '.github' / 'scripts' / 'run-shellcheck.sh').read_text()
        self.assertIn('readonly SHELLCHECK_VERSION="0.11.0"', runner)
        self.assertIn('readonly SHELLCHECK_PLATFORM="linux.x86_64"', runner)
        self.assertIn('8c3be12b05d5c177a04c29e3c78ce89ac86f1595681cab149b65b97c4e227198', runner)
        self.assertIn('https://github.com/koalaman/shellcheck/releases/download/', runner)
        self.assertIn("--proto '=https'", runner)
        self.assertIn('--tlsv1.2', runner)
        self.assertIn('sha256sum --check --strict', runner)
        self.assertLess(runner.index('sha256sum --check --strict'), runner.index('tar --extract'))
        self.assertIn('actual_version=', runner)
        self.assertIn('- "lifecycle/**/*.sh"', shellcheck)
        self.assertNotIn('- "installer/**/*.sh"', shellcheck)
        self.assertIn('ShellCheck lifecycle scripts', shellcheck)
        self.assertIn('if ! find lifecycle', runner)
        self.assertIn('sort -z >"$scripts_inventory"', runner)
        self.assertIn('done <"$scripts_inventory"', runner)
        self.assertNotIn('done < <(find', runner)
        self.assertIn('--severity=error', runner)

    def test_always_running_repository_gate_is_read_only_and_complete(self):
        workflow = (ROOT / '.github' / 'workflows' / 'repository-gates.yml').read_text()
        qa = (ROOT / 'QA.md').read_text()

        self.assertIn('name: Repository gates', workflow)
        self.assertRegex(workflow, r'(?m)^  pull_request:\s*$')
        self.assertNotIn('paths:', workflow)
        self.assertIn('permissions:\n  contents: read', workflow)
        self.assertNotIn('write', workflow)
        self.assertIn('timeout-minutes: 15', workflow)
        self.assertIn('cancel-in-progress: true', workflow)
        self.assertIn('uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1', workflow)
        self.assertIn('fetch-depth: 0', workflow)
        self.assertIn('persist-credentials: false', workflow)
        self.assertIn('uses: actions/setup-python@5fda3b95a4ea91299a34e894583c3862153e4b97', workflow)
        self.assertIn('python3 -m pip install --require-hashes -r .github/requirements/repository-gates.txt', workflow)
        self.assertIn('python3 -m unittest discover -s tests', workflow)
        self.assertIn('for script in lifecycle/*.sh installer/*.sh', workflow)
        self.assertIn('bash -n "$script"', workflow)
        self.assertIn('python3 -m py_compile scripts/*.py tests/*.py', workflow)
        self.assertIn('["git", "ls-files", "-z", "--", "*.yml", "*.yaml"]', workflow)
        self.assertIn('yaml.safe_load(path.read_text())', workflow)
        self.assertIn('CURRENT_SHA: ${{ github.sha }}', workflow)
        self.assertIn('empty_tree=$(git hash-object -t tree /dev/null)', workflow)
        self.assertIn('git diff --check "$empty_tree" "$CURRENT_SHA"', workflow)
        self.assertNotIn('github.event.before', workflow)
        self.assertNotIn('github.event.pull_request.base.sha', workflow)
        self.assertIn('complete current repository tree', qa)
        self.assertIn('including documentation-only changes', qa)
        requirements = (ROOT / '.github' / 'requirements' / 'repository-gates.txt').read_text()
        self.assertIn('PyYAML==6.0.3', requirements)
        self.assertRegex(requirements, r'--hash=sha256:[0-9a-f]{64}')

    def test_maintainer_workflow_documents_repo_operations(self):
        docs_index = (ROOT / 'docs' / 'README.md').read_text()
        contributor_path = (ROOT / 'docs' / 'contribute-and-maintain.md').read_text()
        maintainer = (ROOT / 'docs' / 'maintainer-workflow.md').read_text()
        changelog = (ROOT / 'CHANGELOG.md').read_text()

        self.assertIn('contribute-and-maintain.md', docs_index)
        self.assertIn('maintainer-workflow.md', contributor_path)
        self.assertIn('GitHub is configured to delete merged branches automatically', maintainer)
        self.assertIn('The GitHub Wiki is not used for canonical docs', maintainer)
        self.assertIn('type: security', maintainer)
        self.assertIn('area: github-actions', maintainer)
        self.assertIn('needs-sos-report', maintainer)
        self.assertIn('SOS report triage', maintainer)
        self.assertIn('do not quote them back in public', maintainer)
        self.assertIn('move the conversation to [`SECURITY.md`](../SECURITY.md)', maintainer)
        self.assertIn('Remove `needs-sos-report` once', maintainer)
        self.assertIn('Dependabot for GitHub Actions updates', maintainer)
        self.assertIn('Dependabot runs weekly and groups coupled GitHub Actions', maintainer)
        self.assertIn('Do not auto-merge GitHub Actions updates', maintainer)
        self.assertIn('expected maintenance work, not an automation outage or product regression', maintainer)
        self.assertIn('GitHub Actions annotations report deprecations', maintainer)
        self.assertIn('Official MISP Docker upstream drift PRs', maintainer)
        self.assertIn('| A | An official component release changed, or component defaults changed', maintainer)
        self.assertIn('| B | `docker-compose.yml` service blocks', maintainer)
        self.assertIn('| C | `template.env` key inventory/defaults or selected README operator guidance', maintainer)
        self.assertIn('A+B+C', maintainer)
        self.assertIn('A new upstream commit by itself is comparison context and does not open a PR', maintainer)
        self.assertIn('Never merge the upstream lockfile PR as "validated compatible" evidence by itself', maintainer)
        self.assertIn('Private vulnerability reporting is enabled', maintainer)
        self.assertIn('Branch protection should be added once', maintainer)
        self.assertIn('manager release/ref × official MISP Docker component set = validation status', maintainer)
        self.assertIn('maintainer workflow guide', changelog)

    def test_sos_report_docs_define_public_safe_bug_reporting(self):
        sos = (ROOT / 'docs' / 'sos-report.md').read_text()
        readme = (ROOT / 'README.md').read_text()
        docs_index = (ROOT / 'docs' / 'README.md').read_text()
        contributing = (ROOT / 'CONTRIBUTING.md').read_text()
        security = (ROOT / 'SECURITY.md').read_text()
        bug_template = (ROOT / '.github' / 'ISSUE_TEMPLATE' / 'bug_report.yml').read_text()
        changelog = (ROOT / 'CHANGELOG.md').read_text()

        self.assertIn('Anonymous SOS reports', sos)
        self.assertIn('manual-sos-v1', sos)
        self.assertIn('Prefer over-redaction', sos)
        self.assertIn('Do **not** use a public SOS report for suspected security vulnerabilities', sos)
        self.assertIn('Never include:', sos)
        self.assertIn('`.env` contents', sos)
        self.assertIn('`.installer-state.json` contents', sos)
        self.assertIn('raw logs', sos)
        self.assertIn('database dumps', sos)
        self.assertIn('backup archives', sos)
        self.assertIn('MISP event data', sos)
        self.assertIn('[REDACTED_IP]', sos)
        self.assertIn('[REDACTED_HOST]', sos)
        self.assertIn('[REDACTED_SECRET]', sos)
        self.assertIn('Maintainer triage checklist', sos)
        self.assertIn('needs-sos-report', sos)
        self.assertIn('maintainer-workflow.md#sos-report-triage', sos)
        self.assertIn('docs/sos-report.md', readme)
        self.assertIn('sos-report.md', docs_index)
        self.assertIn('docs/sos-report.md', contributing)
        self.assertIn('docs/sos-report.md', security)
        self.assertIn('Anonymous SOS report', bug_template)
        self.assertIn('I reviewed the report before posting', bug_template)
        self.assertIn('sos report documentation', changelog.lower())
        self.assertIn('one monotonic end-to-end deadline', sos)
        self.assertIn('--timeout SECONDS', sos)

    def test_sos_report_command_generates_sanitized_public_report(self):
        with tempfile.TemporaryDirectory() as td:
            install_dir = Path(td) / 'private-install'
            install_dir.mkdir()
            (install_dir / '.env').write_text(
                '\n'.join([
                    'CORE_TAG=v2.5.43',
                    'MODULES_TAG=v3.0.8',
                    'GUARD_TAG=v1.2',
                    'CORE_RUNNING_TAG=v2.5.43',
                    'MODULES_RUNNING_TAG=v3.0.8',
                    'GUARD_RUNNING_TAG=v1.2',
                    'MYSQL_PASSWORD_VALUE=do-not-print',
                ]) + '\n'
            )
            (install_dir / '.installer-state.json').write_text('{"base_url":"https://private.example.net"}\n')
            output = Path(td) / 'sos.md'
            result = subprocess.check_output([
                str(ROOT / 'lifecycle' / 'sos-report.sh'),
                '--no-docker',
                '--workflow', 'fresh-install',
                '--install-dir', str(install_dir),
                '--output', str(output),
                '--explain-redaction',
            ], text=True, cwd=ROOT)
            self.assertIn('SOS report written', result)
            report = output.read_text()
            self.assertIn('# MISP Docker Lifecycle Manager SOS Report', report)
            self.assertIn('Report format: generated-sos-v2', report)
            self.assertIn('Affected workflow: fresh-install', report)
            self.assertIn('Default install directory used: no', report)
            self.assertIn('CORE_TAG: v2.5.43', report)
            self.assertIn('Docker checks enabled: no', report)
            self.assertIn('Structured health check enabled: no', report)
            self.assertIn('Overall health: not-checked', report)
            self.assertIn('## Deliberately not collected', report)
            self.assertIn('Raw helper, Docker, Compose', report)
            self.assertIn('Backup presence, names, paths, counts', report)
            self.assertIn('Review before sharing publicly', report)
            self.assertIn('does not depend on regex redaction', report)
            self.assertNotIn(str(install_dir), report)
            self.assertNotIn('do-not-print', report)
            self.assertNotIn('private.example.net', report)
            self.assertEqual(oct(output.stat().st_mode & 0o777), '0o600')

    def test_sos_report_command_supports_no_health_mode_with_backup_shape(self):
        with tempfile.TemporaryDirectory() as td:
            install_dir = Path(td) / 'private-install'
            backups = install_dir / 'backups' / 'private-backup-name'
            backups.mkdir(parents=True)
            (install_dir / '.env').write_text('CORE_TAG=v2.5.43\n')
            (install_dir / 'docker-compose.yml').write_text('services: {}\n')
            output = Path(td) / 'sos-no-health.md'
            subprocess.check_call([
                str(ROOT / 'lifecycle' / 'sos-report.sh'),
                '--workflow', 'backup',
                '--install-dir', str(install_dir),
                '--output', str(output),
                '--no-health-commands',
            ], cwd=ROOT)
            report = output.read_text()
            self.assertIn('Docker checks enabled: yes', report)
            self.assertIn('Structured health check enabled: no', report)
            self.assertIn('Overall health: not-checked', report)
            self.assertIn('Backup presence, names, paths, counts', report)
            self.assertNotIn('Backup set count:', report)
            self.assertNotIn('Latest backup detected:', report)
            self.assertNotIn(str(install_dir), report)
            self.assertNotIn('private-backup-name', report)

    def test_sos_redaction_helper_redacts_sensitive_samples(self):
        sample = '\n'.join([
            'url=https://secret.example.net/path',
            'ip=203.0.113.5',
            'email=admin@example.net',
            'token=abcdef0123456789abcdef0123456789',
            'path=/home/example/private',
        ])
        redacted = subprocess.check_output(
            ['python3', str(ROOT / 'scripts' / 'redact-sos-report.py'), '/tmp/private-demo'],
            input=sample,
            text=True,
            cwd=ROOT,
        )
        self.assertIn('https://[REDACTED_HOST]', redacted)
        self.assertIn('[REDACTED_IP]', redacted)
        self.assertIn('[REDACTED_EMAIL]', redacted)
        self.assertIn('[REDACTED_SECRET]', redacted)
        self.assertIn('[REDACTED_PATH]', redacted)
        self.assertNotIn('secret.example.net', redacted)
        self.assertNotIn('203.0.113.5', redacted)
        self.assertNotIn('admin@example.net', redacted)
        self.assertNotIn('/home/example', redacted)

    def test_v1_4_1_release_is_validated_and_historical_evidence_is_preserved(self):
        version = (ROOT / 'VERSION').read_text().strip()
        readme = (ROOT / 'README.md').read_text()
        compatibility = (ROOT / 'docs' / 'compatibility.md').read_text()
        matrix = (ROOT / 'docs' / 'validation' / 'matrix.md').read_text()
        readiness = (ROOT / 'docs' / 'production-readiness.md').read_text()
        final_report = (ROOT / 'docs' / 'validation' / 'compatibility-v1.0.0-misp-core-v2.5.43.md').read_text()
        upstream_report = (ROOT / 'docs' / 'validation' / 'compatibility-v1.0.0-misp-core-v2.5.44.md').read_text()
        v1_1_report = (ROOT / 'docs' / 'validation' / 'compatibility-v1.1.0-misp-core-v2.5.44.md').read_text()
        v1_3_report = (ROOT / 'docs' / 'validation' / 'compatibility-v1.3.0-misp-core-v2.5.44.md').read_text()
        v1_3_1_report = (ROOT / 'docs' / 'validation' / 'compatibility-v1.3.1-misp-core-v2.5.44.md').read_text()
        v1_4_report = (ROOT / 'docs' / 'validation' / 'compatibility-v1.4.0-misp-core-v2.5.44.md').read_text()
        v1_4_1_previous_report = (ROOT / 'docs' / 'validation' / 'compatibility-v1.4.1-misp-core-v2.5.44.md').read_text()
        v1_4_1_report = (ROOT / 'docs' / 'validation' / 'compatibility-v1.4.1-misp-core-v2.5.45.md').read_text()
        channels = json.loads((ROOT / '.release-channels.json').read_text())
        changelog = (ROOT / 'CHANGELOG.md').read_text()
        security = (ROOT / 'SECURITY.md').read_text()

        self.assertEqual(version, '1.4.1')
        self.assertIn('Current `VERSION` value on `main`: `1.4.1`', readme)
        self.assertIn('Latest published | `v1.4.1`', readme)
        self.assertIn('Latest validated | `v1.4.1`', readme)
        self.assertIn('exact-tag compatibility evidence', readme)
        self.assertIn('Release channels', readme)
        self.assertIn('Latest published', readme)
        self.assertIn('Latest validated', readme)
        self.assertNotIn('**NOT PRODUCTION READY**', readme)
        self.assertIn('git checkout v1.4.1', readme)
        self.assertNotIn('git checkout v1.3.1', readme)
        self.assertIn('latest published and latest validated release is `v1.4.1`', readme)
        self.assertIn('It passed exact-tag and published-artifact validation with core `v2.5.45`, modules `v3.0.9`, and guard `v1.2`', readme)
        self.assertIn('core `v2.5.48`, modules `v3.0.10`, and a separated `misp-nginx` service contract', readme)
        self.assertIn('**not yet supported or validated**', readme)
        self.assertIn('docs/validation/README.md', readme)
        self.assertIn('| `main` adaptation workstream | `v2.5.48` | `v3.0.10` | `v1.2` | 🟡 Pending implementation and validation |', compatibility)
        self.assertIn('| `v1.4.1` release tag | `v2.5.45` | `v3.0.9` | `v1.2` | ✅ Validated compatible | 2026-09-03 |', compatibility)
        self.assertIn('| `v1.4.1` release tag | `v2.5.44` | `v3.0.9` | `v1.2` | ✅ Validated compatible | 2026-07-31 |', compatibility)
        self.assertIn('| `v1.4.0` release tag | `v2.5.44` | `v3.0.9` | `v1.2` | ✅ Validated compatible | 2026-07-30 |', compatibility)
        self.assertIn('published operator-bundle artifact passed the complete exact-tag/package-artifact lifecycle matrix', compatibility)
        self.assertIn('| `v1.3.1` release tag | `v2.5.44` | `v3.0.9` | `v1.2` | ✅ Validated compatible | 2026-07-23 |', compatibility)
        self.assertIn('| `v1.3.0` release tag | `v2.5.44` | `v3.0.9` | `v1.2` | ✅ Validated compatible | 2026-07-23 |', compatibility)
        self.assertIn('`v1.2.0` release tag', compatibility)
        self.assertIn('| `v1.2.0` release tag | `v2.5.44` | `v3.0.9` | `v1.2` | ✅ Validated compatible | 2026-07-22 |', compatibility)
        self.assertIn('compatibility-v1.3.1-misp-core-v2.5.44.md', compatibility)
        self.assertIn('compatibility-v1.3.0-misp-core-v2.5.44.md', compatibility)
        self.assertIn('compatibility-v1.2.0-misp-core-v2.5.44.md', compatibility)
        self.assertIn('`v1.1.0` release tag', compatibility)
        self.assertIn('compatibility-v1.1.0-misp-core-v2.5.44.md', compatibility)
        self.assertIn('`v1.0.0` release tag', compatibility)
        self.assertIn('compatibility-v1.0.0-misp-core-v2.5.44.md', compatibility)
        self.assertIn('compatibility-v1.0.0-misp-core-v2.5.43.md', compatibility)
        self.assertIn('`v2.5.44`', compatibility)
        self.assertIn('`v3.0.9`', compatibility)
        self.assertIn('`v1.0.0-rc.3` release candidate tag', compatibility)
        self.assertIn('✅ Validated compatible', compatibility)
        self.assertIn('| `v1.4.1` release tag | `v2.5.45` | `v3.0.9` | `v1.2` | ✅ Validated compatible | ✅ | ✅ | ✅ | ✅ | ✅ |', matrix)
        self.assertIn('| `v1.4.1` release tag | `v2.5.44` | `v3.0.9` | `v1.2` | ✅ Validated compatible | ✅ | ✅ | ✅ | ✅ | ✅ |', matrix)
        self.assertIn('| `v1.4.0` release tag | `v2.5.44` | `v3.0.9` | `v1.2` | ✅ Validated compatible | ✅ | ✅ | ✅ | ✅ | ✅ |', matrix)
        self.assertIn('compatibility-v1.4.0-misp-core-v2.5.44.md', matrix)
        self.assertIn('| `v1.3.1` release tag | `v2.5.44` | `v3.0.9` | `v1.2` | ✅ Validated compatible | ✅ | ✅ | ✅ | ✅ | ✅ |', matrix)
        self.assertIn('| `v1.3.0` release tag | `v2.5.44` | `v3.0.9` | `v1.2` | ✅ Validated compatible | ✅ | ✅ | ✅ | ✅ | ✅ |', matrix)
        self.assertIn('`v1.2.0` release tag', matrix)
        self.assertIn('| `v1.2.0` release tag | `v2.5.44` | `v3.0.9` | `v1.2` | ✅ Validated compatible | ✅ | ✅ | ✅ | ✅ | ✅ |', matrix)
        self.assertIn('compatibility-v1.3.1-misp-core-v2.5.44.md', matrix)
        self.assertIn('compatibility-v1.3.0-misp-core-v2.5.44.md', matrix)
        self.assertIn('compatibility-v1.2.0-misp-core-v2.5.44.md', matrix)
        self.assertIn('`v1.1.0` release tag', matrix)
        self.assertIn('compatibility-v1.1.0-misp-core-v2.5.44.md', matrix)
        self.assertIn('`v1.0.0` release tag', matrix)
        self.assertIn('compatibility-v1.0.0-misp-core-v2.5.44.md', matrix)
        self.assertIn('compatibility-v1.0.0-misp-core-v2.5.43.md', matrix)
        self.assertIn('`v1.4.1` release-validation state', readiness)
        self.assertIn('`v1.4.0` release-validation state', readiness)
        self.assertIn('`v1.3.1` release-validation state', readiness)
        self.assertIn('`v1.3.0` release-validation state', readiness)
        self.assertIn('`v1.3.1` packages lifecycle safety hardening added after the `v1.3.0` tag', readiness)
        self.assertIn('`v1.3.0` packages work added after the `v1.2.0` tag', readiness)
        self.assertIn('published operator-bundle artifact passed the complete lifecycle validation matrix', readiness)
        self.assertIn('`v1.1.0` release-validation state', readiness)
        self.assertIn('core `v2.5.45`, modules `v3.0.9`, guard `v1.2`', readiness)
        self.assertIn('| `v1.4.1` | Current published and latest validated-compatible release', security)
        self.assertIn('| `v1.4.0` | Previous stable release with retained compatibility evidence', security)
        self.assertIn('| `v1.3.1` | Previous stable release with retained compatibility evidence', security)
        self.assertIn('| `v1.3.0` | Previous stable release with retained compatibility evidence', security)
        self.assertIn('| `v1.2.0` | Previous stable release with retained compatibility evidence', security)
        self.assertIn('| `v1.1.0` | Previous stable release with retained compatibility evidence', security)
        self.assertIn('| `v1.0.0` | Previous stable release with retained historical compatibility evidence', security)
        self.assertIn('## [1.4.1] - 2026-07-31', changelog)
        self.assertIn('## [1.4.0] - 2026-07-30', changelog)
        self.assertIn('## [1.3.1] - 2026-07-23', changelog)
        self.assertIn('## [1.3.0] - 2026-07-23', changelog)
        self.assertIn('## [1.2.0] - 2026-07-22', changelog)
        self.assertIn('## [1.1.0] - 2026-07-21', changelog)
        self.assertIn('## [1.0.0] - 2026-07-15', changelog)
        self.assertIn('Mark final `v1.0.0` as validated compatible', changelog)
        self.assertIn('Overall result | ✅ Validated compatible', final_report)
        self.assertIn('Total duration | 2300 seconds', final_report)
        self.assertIn('MISP core tag | `v2.5.44`', upstream_report)
        self.assertIn('MISP modules tag | `v3.0.9`', upstream_report)
        self.assertIn('targeted lifecycle rerun', upstream_report)
        self.assertIn('Manager commit | `a0172cc1708803ce80f8542ec467515b1c44f5fb`', v1_1_report)
        self.assertIn('Overall result | ✅ Validated compatible', v1_1_report)
        self.assertIn('Overall result | ✅ Validated compatible', v1_3_1_report)
        self.assertIn('published operator-bundle artifact', v1_3_1_report)
        self.assertIn('Monitoring healthcheck | ✅ Passed', v1_3_1_report)
        self.assertIn('Manager commit | `a94dd7dbf1bb3d13a2342c9c95f36f6695eae4fc`', v1_4_report)
        self.assertIn('Overall result | ✅ Validated compatible', v1_4_1_report)
        self.assertIn('published `v1.4.1` operator-bundle artifact', v1_4_1_report)
        self.assertIn('MISP core tag | `v2.5.45`', v1_4_1_report)
        self.assertIn('Scenario count | 11', v1_4_1_report)
        self.assertIn('published `v1.4.1` operator-bundle artifact', v1_4_1_previous_report)
        self.assertIn('Overall result | ✅ Validated compatible', v1_4_report)
        self.assertIn('published `v1.4.0` operator-bundle artifact', v1_4_report)
        self.assertIn('Explicit remote reverse proxy | ✅ Passed', v1_4_report)
        self.assertIn('Docker-aware filtering allowed the proxy and denied a separate source', v1_4_report)
        self.assertIn('Overall result | ✅ Validated compatible', v1_3_report)
        self.assertIn('Total duration | 3025 seconds', v1_3_report)
        self.assertIn('published operator-bundle artifact', v1_3_report)
        self.assertIn('canonical `./lifecycle/*.sh` command path', v1_3_report)
        self.assertIn('retained `./installer/*.sh` compatibility wrappers', v1_3_report)
        self.assertIn('Monitoring healthcheck | ✅ Passed', v1_3_report)
        self.assertIn('validation-harness or validation-infrastructure defects', v1_1_report)
        self.assertIn('The first full run established five passing scenarios', v1_1_report)
        self.assertIn('transient pre-install network-readiness failures', v1_1_report)
        self.assertIn('restore passed in the final rerun after the validation readiness check was corrected', v1_1_report)
        self.assertEqual(channels['schema_version'], 1)
        self.assertEqual(channels['latest_published'], 'v1.4.1')
        self.assertEqual(channels['latest_validated'], 'v1.4.1')
        for channel in ('latest_published', 'latest_validated'):
            self.assertRegex(channels[channel], r'^v\d+\.\d+\.\d+$')
            self.assertIn(f'`{channels[channel]}` release tag', compatibility)

    def test_primary_readme_focuses_on_current_release_and_routes_history_to_archive(self):
        readme = (ROOT / 'README.md').read_text()
        self.assertIn('Latest published | `v1.4.1`', readme)
        self.assertIn('Latest validated | `v1.4.1`', readme)
        self.assertIn('docs/validation/README.md', readme)
        self.assertNotIn('`v1.1.0` release tag', readme)
        self.assertNotIn('`v1.0.0` release tag', readme)
        self.assertNotIn('release candidate tag', readme)
        self.assertNotIn('`v0.', readme)
        self.assertNotIn('historical pre-1.0 metadata markers', readme)


if __name__ == '__main__':
    unittest.main()
