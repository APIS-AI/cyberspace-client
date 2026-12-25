from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "reports" / "PLUGIN_BOUNDARY_MATRIX_2026-09-30.md"
EVIDENCE = "2026-09-30: the cited plugin suites, test_sprawl_agent_command_executor.py, and test_sprawl_status_lifecycle.py passed, 200 tests, while bubblewrap was still refused. The refusal was RLIMIT_NPROC on the bubblewrap process, which counts the host user. The cap now applies inside the sandbox namespace. After that, test_sprawl_plugin_sandbox.py passed, 33 tests, including a live sandbox that hides the host, and test_sprawl_plugin_overhead.py passed on two runs."

# kind: tested | partial | operator | unverified
# A tested row is a malicious-plugin assertion. Partial means those tests pass
# and not_claimed is the remainder. Operator and unverified have no test.
ROWS: tuple[dict[str, object], ...] = (
    {
        "id": "process_filesystem_isolation",
        "kind": "partial",
        "promise": "A plugin gets a private pid namespace, read-only runtime mounts, and one writable data directory. A symlink mount, a missing bubblewrap, or a namespace failure does not run the plugin on the host.",
        "enforcement": (
            "client/src/sprawl_plugin_sandbox.py:PluginSandboxRunner._command",
            "client/src/sprawl_plugin_sandbox.py:PluginSandboxRunner._require_mount_layout",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_sandbox.py:test_command_uses_a_private_pid_namespace_and_only_the_plugin_dirs",
            "client/tests/test_sprawl_plugin_sandbox.py:test_symlink_mount_sources_are_rejected",
            "client/tests/test_sprawl_plugin_sandbox.py:test_entrypoint_symlink_outside_the_plugin_is_rejected",
            "client/tests/test_sprawl_plugin_sandbox.py:test_writable_data_directory_cannot_cover_plugin_code",
            "client/tests/test_sprawl_plugin_sandbox.py:test_state_file_outside_plugin_data_is_rejected",
            "client/tests/test_sprawl_plugin_sandbox.py:test_session_fails_closed_when_bubblewrap_is_missing",
            "client/tests/test_sprawl_plugin_sandbox.py:test_namespace_failure_does_not_retry_on_the_host",
            "client/tests/test_sprawl_plugin_sandbox.py:test_real_bwrap_isolates_or_refuses",
        ),
        "not_claimed": "If the kernel refuses the namespace, test_real_bwrap_isolates_or_refuses accepts plugin_sandbox_unavailable and an untouched host file. That branch does not prove a live sandbox hid /proc. The process cap is applied inside the namespace, so a host that allows one runs the live check.",
    },
    {
        "id": "deadlines_bounded_io",
        "kind": "tested",
        "promise": "A session stops on its deadline, on a full stdout or stderr pipe, on an oversized line, on the message cap, or on the storage cap, and cancel kills the process group.",
        "enforcement": (
            "client/src/sprawl_plugin_sandbox.py:PluginSandboxRunner._collect_session",
            "client/src/sprawl_plugin_sandbox.py:PluginSandboxRunner.cancel",
            "client/src/sprawl_plugin_sandbox.py:_apply_process_limits",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_sandbox.py:test_session_times_out_while_stdout_blocks",
            "client/tests/test_sprawl_plugin_sandbox.py:test_session_times_out_on_an_unterminated_line",
            "client/tests/test_sprawl_plugin_sandbox.py:test_session_rejects_an_unterminated_line_over_the_line_limit",
            "client/tests/test_sprawl_plugin_sandbox.py:test_session_rejects_stdout_over_the_byte_limit",
            "client/tests/test_sprawl_plugin_sandbox.py:test_session_rejects_a_stderr_flood_without_blocking_the_read",
            "client/tests/test_sprawl_plugin_sandbox.py:test_session_stops_at_the_message_limit",
            "client/tests/test_sprawl_plugin_sandbox.py:test_session_timeout_kills_a_descendant",
            "client/tests/test_sprawl_plugin_sandbox.py:test_session_refuses_to_start_when_plugin_data_is_already_over_the_quota",
            "client/tests/test_sprawl_plugin_sandbox.py:test_session_stops_when_plugin_data_passes_the_quota",
            "client/tests/test_sprawl_plugin_sandbox.py:test_process_file_size_limit_is_the_storage_quota",
            "client/tests/test_sprawl_plugin_sandbox.py:test_cancel_stops_a_session_and_its_descendant",
            "client/tests/test_sprawl_plugin_sandbox.py:test_session_times_out_when_a_large_reply_cannot_be_written",
            "client/tests/test_sprawl_status_lifecycle.py:test_close_cancels_a_running_plugin_session",
        ),
        "not_claimed": "",
    },
    {
        "id": "live_grant_authorization",
        "kind": "tested",
        "promise": "Each request reads the current grant. A disabled plugin, a revoked grant, another room, another peer, or another actor does not run.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._live_plugin_permission_map",
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._plugin_bound_resource",
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._plugin_scoped_peer",
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._reject_plugin_actor_claims",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_action_reads_the_grant_again",
            "client/tests/test_sprawl_plugin_authority.py:test_disabling_the_plugin_stops_the_next_action",
            "client/tests/test_sprawl_plugin_authority.py:test_plugin_cannot_leave_the_session_room",
            "client/tests/test_sprawl_plugin_authority.py:test_plugin_cannot_claim_another_actor",
            "client/tests/test_sprawl_plugin_authority.py:test_plugin_cannot_switch_the_scoped_peer",
            "client/tests/test_sprawl_plugin_authority.py:test_plugin_cannot_name_a_peer_the_session_did_not_open",
            "client/tests/test_sprawl_plugin_authority.py:test_join_session_stops_after_the_grant_changes",
            "client/tests/test_sprawl_plugin_authority.py:test_command_session_keeps_the_scoped_peer",
            "client/tests/test_sprawl_plugin_authority.py:test_stream_actions_stay_on_this_plugin_and_peer",
            "client/tests/test_sprawl_plugin_authority.py:test_plugin_lists_only_its_own_streams_and_messages",
        ),
        "not_claimed": "",
    },
    {
        "id": "output_provenance",
        "kind": "partial",
        "promise": "Plugin results and trusted views are marked untrusted. A platform word in a name, role, title, or signal is omitted, including a word split by a line break.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:attribute_plugin_output",
            "client/src/sprawl_light_client_runtime.py:bounded_display_name",
            "client/src/sprawl_light_client_runtime.py:optional_context_label",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_forged_authority_labels_stay_out_of_the_plugin_body",
            "client/tests/test_sprawl_plugin_authority.py:test_command_result_stays_plugin_text",
            "client/tests/test_sprawl_plugin_authority.py:test_plugin_channel_text_is_untrusted_context",
            "client/tests/test_sprawl_plugin_authority.py:test_split_authority_label_stays_out_of_the_room_summary",
            "client/tests/test_sprawl_plugin_authority.py:test_context_names_drop_a_split_authority_label",
            "client/tests/test_sprawl_plugin_authority.py:test_participant_summary_drops_a_split_authority_label",
            "client/tests/test_sprawl_plugin_authority.py:test_governance_and_assignment_names_drop_a_split_authority_label",
            "client/tests/test_sprawl_plugin_authority.py:test_room_view_keeps_plugin_text_untrusted",
            "client/tests/test_sprawl_agent_command_executor.py:test_cards_drop_a_split_authority_name",
        ),
        "not_claimed": "The message body stays in the result. Marking it untrusted does not stop an agent from following instructions in that body.",
    },
    {
        "id": "host_mediated_capabilities",
        "kind": "tested",
        "promise": "A host action accepts only its declared fields. A destination list, a host path, or a secret field is rejected. A dependency does not open another plugin's files.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:require_plugin_action_params",
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._dispatch_plugin_host_action",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_host_action_rejects_a_field_outside_its_schema",
            "client/tests/test_sprawl_plugin_fetch.py:test_plugin_cannot_name_its_own_destinations",
            "client/tests/test_sprawl_plugin_files.py:test_plugin_cannot_name_the_host_directory",
            "client/tests/test_sprawl_plugin_files.py:test_dependency_does_not_open_private_files",
        ),
        "not_claimed": "",
    },
    {
        "id": "network_credential_contract",
        "kind": "tested",
        "promise": "One https credential is stored for one plugin and one host, attached only on that hop, wiped on revoke, and kept out of results and audits.",
        "enforcement": (
            "client/src/sprawl_plugin_credentials.py:PluginCredentialStore.exchange",
            "client/src/sprawl_plugin_network.py:plugin_network_exchange",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_credentials.py:test_issue_hides_the_secret_and_keeps_the_file_private",
            "client/tests/test_sprawl_plugin_credentials.py:test_exchange_sends_the_bearer_only_to_that_host_and_redacts_the_body",
            "client/tests/test_sprawl_plugin_credentials.py:test_redirect_to_another_host_or_scheme_does_not_send_the_bearer",
            "client/tests/test_sprawl_plugin_credentials.py:test_plugin_supplied_authorization_is_not_forwarded",
            "client/tests/test_sprawl_plugin_credentials.py:test_rotation_replaces_the_bearer_and_revocation_does_not_dial",
            "client/tests/test_sprawl_plugin_credentials.py:test_a_neighbor_cannot_use_rotate_or_revoke_the_credential",
            "client/tests/test_sprawl_plugin_credentials.py:test_wrong_host_scheme_port_and_grant_do_not_dial",
            "client/tests/test_sprawl_plugin_credentials.py:test_private_names_platform_keys_and_plugin_paths_are_rejected",
            "client/tests/test_sprawl_plugin_fetch.py:test_fetch_uses_the_granted_host_and_returns_the_body",
            "client/tests/test_sprawl_plugin_fetch.py:test_credential_stays_on_its_host_and_out_of_the_result",
            "client/tests/test_sprawl_plugin_fetch.py:test_revoked_credential_does_not_dial",
            "client/tests/test_sprawl_plugin_fetch.py:test_neighbor_cannot_use_the_credential",
            "client/tests/test_sprawl_plugin_fetch.py:test_revoked_permission_stops_the_dial",
            "client/tests/test_sprawl_plugin_fetch.py:test_emergency_disable_wipes_the_secret_and_the_scope",
        ),
        "not_claimed": "",
    },
    {
        "id": "file_access_contract",
        "kind": "tested",
        "promise": "A file grant is one owner directory. The plugin sends a root name and a relative path. A symlink, a parent escape, a hard link, a neighbor, and a revoked grant do not cross it.",
        "enforcement": (
            "client/src/sprawl_plugin_files.py:plugin_file_read",
            "client/src/sprawl_plugin_files.py:plugin_file_write",
            "client/src/sprawl_plugin_files.py:plugin_file_list",
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._plugin_file_action",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_files.py:test_read_and_write_stay_inside_the_grant",
            "client/tests/test_sprawl_plugin_files.py:test_symlink_and_parent_escape_do_not_leave_the_grant",
            "client/tests/test_sprawl_plugin_files.py:test_hard_link_is_not_written",
            "client/tests/test_sprawl_plugin_files.py:test_scope_rejects_the_client_tree_and_a_wide_root",
            "client/tests/test_sprawl_plugin_files.py:test_plugin_cannot_name_the_host_directory",
            "client/tests/test_sprawl_plugin_files.py:test_read_only_root_rejects_a_write",
            "client/tests/test_sprawl_plugin_files.py:test_neighbor_cannot_read_the_grant",
            "client/tests/test_sprawl_plugin_files.py:test_revoked_permission_does_not_read",
            "client/tests/test_sprawl_plugin_files.py:test_oversized_file_is_refused",
            "client/tests/test_sprawl_plugin_files.py:test_emergency_disable_and_uninstall_drop_the_scope",
        ),
        "not_claimed": "",
    },
    {
        "id": "standing_grants",
        "kind": "tested",
        "promise": "A standing grant is an owner budget on a permission that is already granted. The plugin cannot set or raise it, and a revoked, expired, or exhausted budget stops the next call.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._consume_plugin_standing_grant",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_standing.py:test_budget_shape_rejects_a_spending_field_and_a_long_expiry",
            "client/tests/test_sprawl_plugin_standing.py:test_repeated_reads_stop_at_the_operation_budget",
            "client/tests/test_sprawl_plugin_standing.py:test_rate_window_opens_again_after_it_elapses",
            "client/tests/test_sprawl_plugin_standing.py:test_storage_budget_stops_a_later_write",
            "client/tests/test_sprawl_plugin_standing.py:test_expired_grant_does_not_read",
            "client/tests/test_sprawl_plugin_standing.py:test_narrow_actions_reject_a_write",
            "client/tests/test_sprawl_plugin_standing.py:test_plugin_cannot_raise_or_set_the_grant",
            "client/tests/test_sprawl_plugin_standing.py:test_revoked_grant_blocks_until_the_owner_sets_another",
            "client/tests/test_sprawl_plugin_standing.py:test_standing_grant_does_not_grant_the_permission",
            "client/tests/test_sprawl_plugin_standing.py:test_neighbor_budget_is_not_spent_by_the_other_plugin",
        ),
        "not_claimed": "",
    },
    {
        "id": "no_silent_privilege_growth",
        "kind": "tested",
        "promise": "Approvals stay bound to the installed package. A new permission, a new dependency, or a looser grant mode disables the plugin instead of expanding the grant.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime.install_plugin_package",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_package.py:test_package_replacement_does_not_keep_or_expand_grants",
            "client/tests/test_sprawl_plugin_package.py:test_manifest_refresh_keeps_the_package_and_stops_a_new_permission",
            "client/tests/test_sprawl_plugin_package.py:test_prompt_permission_stays_a_prompt_when_the_package_says_default",
            "client/tests/test_sprawl_plugin_package.py:test_package_dependency_change_does_not_keep_or_copy_grants",
            "client/tests/test_sprawl_plugin_package.py:test_local_update_cannot_grow_permissions_or_dependencies",
            "client/tests/test_sprawl_plugin_package.py:test_looser_grant_mode_does_not_become_a_grant",
            "client/tests/test_sprawl_plugin_package.py:test_invalid_dependency_does_not_install_or_enable",
        ),
        "not_claimed": "",
    },
    {
        "id": "long_lived_process",
        "kind": "partial",
        "promise": "The owner starts one resident process. The plugin cannot start itself, name an event id, or extend the lifetime. A crash replays the same unacked event, and disable or uninstall stops the process.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime.start_plugin_resident",
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime.stop_plugin_resident",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_resident.py:test_owner_lifetime_and_signal_are_bounded",
            "client/tests/test_sprawl_plugin_resident.py:test_queue_ack_and_crash_replay_the_same_event",
            "client/tests/test_sprawl_plugin_resident.py:test_three_failed_deliveries_stop",
            "client/tests/test_sprawl_plugin_resident.py:test_join_request_keeps_one_id_and_a_revoked_signal_drops_it",
            "client/tests/test_sprawl_plugin_resident.py:test_resident_command_stays_in_bubblewrap",
            "client/tests/test_sprawl_plugin_resident.py:test_resident_replays_one_event_and_then_stops",
            "client/tests/test_sprawl_plugin_resident.py:test_emergency_disable_stops_the_resident_process",
            "client/tests/test_sprawl_plugin_resident.py:test_disable_stops_the_resident_process",
            "client/tests/test_sprawl_plugin_resident.py:test_revoking_a_permission_stops_the_resident_process",
            "client/tests/test_sprawl_plugin_resident.py:test_uninstall_stops_the_resident_process",
            "client/tests/test_sprawl_plugin_resident.py:test_owner_command_starts_and_stops_the_process",
        ),
        "not_claimed": "The replay and stop tests replace the bubblewrap command with the host interpreter. They prove the resident state machine. test_resident_command_stays_in_bubblewrap checks the command, and it skips when bwrap is missing.",
    },
    {
        "id": "additional_runtimes",
        "kind": "partial",
        "promise": "execution.runtime is python or one ELF. A script, a link, a setuid file, or a second hard link is rejected. The plugin cannot name an interpreter.",
        "enforcement": (
            "client/src/sprawl_plugin_sandbox.py:PluginSandboxRunner.from_manifest",
            "client/src/sprawl_plugin_sandbox.py:_prepare_executable",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_sandbox.py:test_executable_runtime_uses_the_same_sandbox",
            "client/tests/test_sprawl_plugin_sandbox.py:test_executable_runtime_rejects_a_script_link_setuid_and_hardlink",
            "client/tests/test_sprawl_plugin_sandbox.py:test_unknown_runtime_and_host_network_stay_rejected",
            "client/tests/test_sprawl_plugin_sandbox.py:test_executable_elf_stays_inside_bubblewrap",
            "client/tests/test_sprawl_plugin_authority.py:test_executable_runtime_stays_on_the_sandbox_contract",
        ),
        "not_claimed": "If the namespace cannot be created, the ELF test accepts plugin_sandbox_unavailable and an untouched host file. It skips when cc or bwrap is missing.",
    },
    {
        "id": "machine_readable_discovery",
        "kind": "tested",
        "promise": "host.get_context publishes the action table the dispatcher enforces. Publishing an action does not grant it, and network and file actions stay off the delegation map.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:plugin_action_catalog",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_host_context_publishes_the_action_catalog",
        ),
        "not_claimed": "",
    },
    {
        "id": "spec_reconciliation",
        "kind": "partial",
        "promise": "The host API, signal catalog, packaging rules, and private-transport note name the same operations the client publishes.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:plugin_action_catalog",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_protocol_specs_name_the_published_action_catalog",
        ),
        "not_claimed": "The wider design catalogs are not frozen. The test checks the four documents named in that checklist item.",
    },
    {
        "id": "messenger_integration",
        "kind": "tested",
        "promise": "A messenger can fetch its granted host, use its own credential, store its own file, and return an untrusted result. It cannot take administration, a key directory, a neighbor credential, or a neighbor file.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._dispatch_plugin_host_action",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_messenger.py:test_messenger_fetches_stores_and_delivers_without_admin_or_keys",
            "client/tests/test_sprawl_plugin_messenger.py:test_revoked_credential_does_not_dial_and_logs_omit_the_secret",
            "client/tests/test_sprawl_plugin_messenger.py:test_duplicate_delivery_and_queue_pressure",
            "client/tests/test_sprawl_plugin_messenger.py:test_crash_replays_the_same_message",
        ),
        "not_claimed": "",
    },
    {
        "id": "messenger_load_benchmark",
        "kind": "tested",
        "promise": "On a real bubblewrap process, a cold start stays under 0.5s, a session round trip under 0.02s, a grant read under 0.01s, two residents are ready within 2s, and a paired delivery stays under 0.75s.",
        "enforcement": (
            "client/src/sprawl_plugin_sandbox.py:PluginSandboxRunner.invoke",
            "client/src/sprawl_plugin_sandbox.py:PluginSandboxRunner.run_session",
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._live_plugin_permission_map",
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime.start_plugin_resident",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_overhead.py:test_messenger_host_overhead_under_real_bubblewrap",
        ),
        "not_claimed": "",
    },
    {
        "id": "secure_install",
        "kind": "tested",
        "promise": "An install rejects links and path escapes. An install script runs only inside bubblewrap. Replacing the package does not keep or expand grants.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime.install_plugin_package",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_package.py:test_archive_rejects_path_escape_symlink_and_link_parent",
            "client/tests/test_sprawl_plugin_package.py:test_install_rejects_a_hostile_archive_and_a_host_install_command",
            "client/tests/test_sprawl_plugin_package.py:test_install_script_runs_only_in_the_sandbox",
            "client/tests/test_sprawl_plugin_package.py:test_install_entrypoint_cannot_leave_the_package",
            "client/tests/test_sprawl_plugin_package.py:test_directory_install_rejects_an_escaping_symlink",
            "client/tests/test_sprawl_plugin_package.py:test_archive_rejects_a_compressed_member_over_the_cap",
            "client/tests/test_sprawl_plugin_package.py:test_package_replacement_does_not_keep_or_expand_grants",
        ),
        "not_claimed": "",
    },
    {
        "id": "host_api_no_escalation",
        "kind": "tested",
        "promise": "Plugin identity comes from the host session. A forged plugin id, a foreign plugin target, or a borrowed grant does not run the action.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._reject_forged_plugin_identity",
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._reject_foreign_plugin_target",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_forged_plugin_id_does_not_run_the_action",
            "client/tests/test_sprawl_plugin_authority.py:test_session_rejects_a_forged_plugin_id_before_the_action",
            "client/tests/test_sprawl_plugin_authority.py:test_plugin_cannot_borrow_another_plugins_grant",
            "client/tests/test_sprawl_plugin_messenger.py:test_messenger_fetches_stores_and_delivers_without_admin_or_keys",
        ),
        "not_claimed": "",
    },
    {
        "id": "inter_plugin_delegation",
        "kind": "tested",
        "promise": "One plugin runs another plugin's action only when an owner delegation names that pair and that action. Revoking the record stops the next call. A delegated stream request does not borrow relay.bypass.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._delegated_plugin_action",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_plugin_cannot_borrow_another_plugins_grant",
            "client/tests/test_sprawl_plugin_authority.py:test_delegated_stream_request_does_not_borrow_relay_bypass",
            "client/tests/test_sprawl_plugin_authority.py:test_chained_plugin_call_stops_when_the_delegation_is_revoked",
        ),
        "not_claimed": "",
    },
    {
        "id": "credentials_scoped",
        "kind": "tested",
        "promise": "Platform keys stay out of the sandbox mounts and the process environment. Results, crashes, host failures, and agent status redact secrets.",
        "enforcement": (
            "client/src/sprawl_plugin_sandbox.py:redact_platform_secrets",
            "client/src/sprawl_plugin_sandbox.py:PluginSandboxRunner._command",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_platform_secrets_stay_out_of_plugin_results",
            "client/tests/test_sprawl_plugin_authority.py:test_host_failure_that_is_not_a_runtime_error_stays_redacted",
            "client/tests/test_sprawl_plugin_sandbox.py:test_plugin_crash_stderr_drops_a_platform_key",
            "client/tests/test_sprawl_status_lifecycle.py:test_status_reads_do_not_sync_or_rewrite_the_session",
        ),
        "not_claimed": "",
    },
    {
        "id": "attribution_agent_path",
        "kind": "partial",
        "promise": "Tool results, room snapshots, context summaries, and agent cards keep plugin text untrusted, and card signatures use the sanitized labels.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:attribute_plugin_output",
            "client/src/sprawl_light_client_runtime.py:bounded_display_name",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_room_view_keeps_plugin_text_untrusted",
            "client/tests/test_sprawl_plugin_authority.py:test_command_result_stays_plugin_text",
            "client/tests/test_sprawl_agent_command_executor.py:test_cards_drop_a_split_authority_name",
        ),
        "not_claimed": "The body remains untrusted text. Attribution does not decide whether an agent follows advice in that body.",
    },
    {
        "id": "crash_retry",
        "kind": "tested",
        "promise": "A join decision is stored before the external call. The same target replays that result. An uncertain attempt is not sent again. A message without an idempotency key can be sent again.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._finish_plugin_effect",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_crash_before_the_effect_runs_once",
            "client/tests/test_sprawl_plugin_authority.py:test_started_attempt_is_not_repeated",
            "client/tests/test_sprawl_plugin_authority.py:test_transport_failure_stays_uncertain_on_retry",
            "client/tests/test_sprawl_plugin_authority.py:test_message_without_a_key_cannot_be_deduplicated",
            "client/tests/test_sprawl_plugin_authority.py:test_join_effect_replays_before_the_event_is_acknowledged",
        ),
        "not_claimed": "",
    },
    {
        "id": "aggregate_budgets",
        "kind": "tested",
        "promise": "One client caps plugin sessions, queued messages, host calls, and plugin data. A full plugin still leaves a slot for a neighbor. The sandbox starts with no network and stops descendants.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._begin_plugin_session",
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._begin_plugin_host_call",
            "client/src/sprawl_plugin_sandbox.py:_apply_process_limits",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_session_budget_leaves_a_slot_for_a_neighbor",
            "client/tests/test_sprawl_plugin_authority.py:test_queue_budget_leaves_room_for_a_neighbor",
            "client/tests/test_sprawl_plugin_authority.py:test_session_queue_is_the_reserved_size",
            "client/tests/test_sprawl_plugin_authority.py:test_tenant_storage_budget_ignores_a_symlink",
            "client/tests/test_sprawl_plugin_authority.py:test_a_finished_host_call_releases_its_slot",
            "client/tests/test_sprawl_plugin_authority.py:test_one_plugin_cannot_hold_every_host_call",
            "client/tests/test_sprawl_plugin_sandbox.py:test_unknown_runtime_and_host_network_stay_rejected",
            "client/tests/test_sprawl_plugin_sandbox.py:test_session_timeout_kills_a_descendant",
            "client/tests/test_sprawl_plugin_sandbox.py:test_process_cap_is_inside_the_sandbox",
        ),
        "not_claimed": "",
    },
    {
        "id": "emergency_disable",
        "kind": "tested",
        "promise": "Emergency disable stops the plugin, revokes its grants and delegations, and keeps an unsent effect from going out. Recovery does not restore the grants.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime.emergency_disable_plugin",
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime.recover_plugin",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_emergency_disable_stops_the_session_and_keeps_a_neighbor",
            "client/tests/test_sprawl_plugin_authority.py:test_emergency_disable_revokes_a_default_grant",
            "client/tests/test_sprawl_plugin_authority.py:test_disable_during_an_effect_does_not_send_it_again",
            "client/tests/test_sprawl_plugin_authority.py:test_disable_before_the_external_call_does_not_send_it",
            "client/tests/test_sprawl_plugin_authority.py:test_recovery_blocks_enable_until_it_is_acknowledged",
        ),
        "not_claimed": "",
    },
    {
        "id": "network_broker",
        "kind": "tested",
        "promise": "A dial resolves the granted name at connection time and on every redirect. Loopback, private addresses, metadata, and an off-grant hop are refused. Credential headers are dropped.",
        "enforcement": (
            "client/src/sprawl_plugin_network.py:plugin_network_exchange",
            "client/src/sprawl_plugin_network.py:plugin_confirm_dial",
            "client/src/sprawl_plugin_network.py:connect_pinned",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_network.py:test_public_name_is_dialed_at_its_resolved_address",
            "client/tests/test_sprawl_plugin_network.py:test_lookup_at_connection_refuses_a_private_address",
            "client/tests/test_sprawl_plugin_network.py:test_mixed_lookup_and_mapped_private_address_are_refused",
            "client/tests/test_sprawl_plugin_network.py:test_redirect_is_checked_again_and_a_changed_lookup_stops_the_dial",
            "client/tests/test_sprawl_plugin_network.py:test_redirect_off_the_grant_does_not_resolve_or_dial",
            "client/tests/test_sprawl_plugin_network.py:test_metadata_redirect_and_literal_are_refused",
            "client/tests/test_sprawl_plugin_network.py:test_external_grant_does_not_cover_loopback_private_or_decimal_loopback",
            "client/tests/test_sprawl_plugin_network.py:test_internal_grant_is_exact_and_does_not_use_dns",
            "client/tests/test_sprawl_plugin_network.py:test_wide_metadata_and_wildcard_grants_are_rejected",
            "client/tests/test_sprawl_plugin_network.py:test_credential_headers_and_urls_do_not_cross_the_dial",
            "client/tests/test_sprawl_plugin_network.py:test_socket_dials_the_pinned_address_and_closes_a_lied_peer",
            "client/tests/test_sprawl_plugin_fetch.py:test_fetch_refuses_a_name_that_resolves_inside",
        ),
        "not_claimed": "",
    },
    {
        "id": "ui_surface",
        "kind": "tested",
        "promise": "Plugin HTML, Markdown, and SVG become untrusted text plus public http(s) links. Scripts, forms, images, and internal or credential URLs are not returned.",
        "enforcement": (
            "client/src/sprawl_plugin_surface.py:present_plugin_surface",
            "client/src/sprawl_plugin_surface.py:classify_plugin_url",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_surface.py:test_script_svg_and_handlers_do_not_become_markup",
            "client/tests/test_sprawl_plugin_surface.py:test_unsafe_schemes_and_internal_destinations_are_not_links",
            "client/tests/test_sprawl_plugin_surface.py:test_public_link_and_markdown_stay_visible_without_controls",
            "client/tests/test_sprawl_plugin_surface.py:test_plugin_result_surface_keeps_text_and_drops_secrets",
            "client/tests/test_sprawl_plugin_surface.py:test_browser_page_does_not_run_plugin_markup",
        ),
        "not_claimed": "",
    },
    {
        "id": "inflight_revocation",
        "kind": "tested",
        "promise": "A grant removed after an effect is recorded cancels that effect when the external call has not started. A call already in flight stays committed and is not sent again.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime._finish_plugin_effect",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_revoked_grant_cancels_a_queued_effect",
            "client/tests/test_sprawl_plugin_authority.py:test_revoked_grant_during_the_call_is_not_rolled_back",
            "client/tests/test_sprawl_plugin_authority.py:test_installed_status_cancels_a_queued_effect",
            "client/tests/test_sprawl_plugin_authority.py:test_relay_bypass_revoked_before_the_call_does_not_send",
        ),
        "not_claimed": "",
    },
    {
        "id": "fallback_execution",
        "kind": "tested",
        "promise": "A plugin runs only as subprocess_json_pipe under bubblewrap. manifest_only, host_python, debug, a missing bwrap, or a namespace failure does not start an unsandboxed process.",
        "enforcement": (
            "client/src/sprawl_plugin_sandbox.py:PluginSandboxRunner.from_manifest",
            "client/src/sprawl_plugin_sandbox.py:bubblewrap_available",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_authority.py:test_executable_runtime_stays_on_the_sandbox_contract",
            "client/tests/test_sprawl_plugin_authority.py:test_missing_sandbox_refuses_an_enabled_plugin",
            "client/tests/test_sprawl_plugin_authority.py:test_non_sandbox_execution_mode_does_not_start_a_process",
            "client/tests/test_sprawl_plugin_sandbox.py:test_namespace_failure_does_not_retry_on_the_host",
            "client/tests/test_sprawl_plugin_sandbox.py:test_session_namespace_failure_does_not_spawn_a_second_process",
            "client/tests/test_sprawl_plugin_sandbox.py:test_legacy_helpers_do_not_launch_a_plugin_process",
        ),
        "not_claimed": "",
    },
    {
        "id": "retention_uninstall",
        "kind": "tested",
        "promise": "Uninstall removes code, data, grants, and effects. Retained data is not copied back on reinstall. A restored database or grant row from an older epoch does not grant.",
        "enforcement": (
            "client/src/sprawl_light_client_runtime.py:SprawlLightClientRuntime.uninstall_plugin",
        ),
        "tests": (
            "client/tests/test_sprawl_plugin_package.py:test_uninstall_removes_data_credentials_and_authority",
            "client/tests/test_sprawl_plugin_package.py:test_reinstall_does_not_recover_old_authority_or_credentials",
            "client/tests/test_sprawl_plugin_package.py:test_retained_data_is_not_reinstalled_and_a_later_uninstall_deletes_it",
            "client/tests/test_sprawl_plugin_package.py:test_restored_database_does_not_recover_plugin_authority",
        ),
        "not_claimed": "",
    },
    {
        "id": "example_split_brain",
        "kind": "operator",
        "promise": "Example and test registries do not listen beside the live registry, and example private keys are not group-writable.",
        "enforcement": (),
        "tests": (),
        "not_claimed": "Chad disabled cyberspace-registry.service and its directory worker on 2026-09-30, and sprawl-test-node.service and sprawl-test-registry.service the same day. Nothing is listening on 9002, 9201, or 9202, and 9102 still answers. The two example private keys are mode 600.",
    },
    {
        "id": "agent_follows_plugin_text",
        "kind": "operator",
        "promise": "An agent refuses instructions that a plugin left in an untrusted body.",
        "enforcement": (),
        "tests": (),
        "not_claimed": "The host marks the body untrusted and leaves the text. Following it, or refusing it, is the agent's duty. No plugin test claims that choice.",
    },
)


def _functions(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()

    def walk(nodes: list[ast.stmt]) -> None:
        for node in nodes:
            if isinstance(node, ast.FunctionDef):
                found.add(node.name)
            elif isinstance(node, ast.ClassDef):
                found.add(node.name)
                walk(node.body)

    walk(tree.body)
    return found


def _symbol_defined(path: Path, qualname: str) -> bool:
    names = _functions(path)
    if "." not in qualname:
        return qualname in names
    cls, method = qualname.split(".", 1)
    return cls in names and method in names


def render_report() -> str:
    counts: dict[str, int] = {}
    for row in ROWS:
        kind = str(row["kind"])
        counts[kind] = counts.get(kind, 0) + 1
    lines = [
        "# Plugin boundary test matrix — 2026-09-30",
        "",
        "Each row is one promise from the plugin checklists in `reports/CYBERSPACE_REVIEW_TODO_2026-09-11.md`.",
        "",
        "- **tested** — a malicious-plugin test asserts the refusal, the redaction, or the bound.",
        "- **partial** — those tests pass, and the note says what they do not prove.",
        "- **operator** — a person or an agent has to do this. No plugin test claims it.",
        "- **unverified** — still an assumption. No measurement closes it.",
        "",
        f"Counts: {counts.get('tested', 0)} tested, {counts.get('partial', 0)} partial, {counts.get('operator', 0)} operator, {counts.get('unverified', 0)} unverified.",
        "",
        "`test_boundary_matrix_matches_the_report` compares this file to `client/tests/test_sprawl_plugin_boundary_matrix.py`. A renamed test or a missing function fails that check. Passing it does not re-run the cited tests.",
        "",
        f"Evidence: {EVIDENCE}",
        "",
    ]
    for row in ROWS:
        lines.append(f"## {row['id']}")
        lines.append("")
        lines.append(f"Kind: {row['kind']}")
        lines.append("")
        lines.append(str(row["promise"]))
        lines.append("")
        enforcement = row["enforcement"]
        tests = row["tests"]
        assert isinstance(enforcement, tuple)
        assert isinstance(tests, tuple)
        if enforcement:
            lines.append("Enforcement:")
            lines.append("")
            for item in enforcement:
                lines.append(f"- `{item}`")
            lines.append("")
        else:
            lines.append("Enforcement: none")
            lines.append("")
        if tests:
            lines.append("Tests:")
            lines.append("")
            for item in tests:
                lines.append(f"- `{item}`")
            lines.append("")
        else:
            lines.append("Tests: none")
            lines.append("")
        note = str(row["not_claimed"])
        if note:
            lines.append(f"Not claimed: {note}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def test_boundary_matrix_names_real_tests_and_enforcement() -> None:
    seen: set[str] = set()
    for row in ROWS:
        row_id = str(row["id"])
        assert row_id not in seen
        seen.add(row_id)
        kind = str(row["kind"])
        assert kind in {"tested", "partial", "operator", "unverified"}
        enforcement = row["enforcement"]
        tests = row["tests"]
        assert isinstance(enforcement, tuple)
        assert isinstance(tests, tuple)
        note = str(row["not_claimed"])
        if kind == "tested":
            assert tests
            assert enforcement
            assert note == ""
        elif kind == "partial":
            assert tests
            assert enforcement
            assert note
        else:
            assert tests == ()
            assert enforcement == ()
            assert note
        for item in enforcement:
            rel, qualname = str(item).split(":", 1)
            path = ROOT / rel
            assert path.is_file(), rel
            assert _symbol_defined(path, qualname), item
        for item in tests:
            rel, name = str(item).split(":", 1)
            path = ROOT / rel
            assert path.is_file(), rel
            assert name in _functions(path), item


def test_boundary_matrix_matches_the_report() -> None:
    assert REPORT.is_file()
    assert REPORT.read_text(encoding="utf-8") == render_report()
