"""A wake is delivered only after an exact native admission readback."""
import importlib.util
import os
from pathlib import Path
from contextlib import asynccontextmanager
import sys
import types
import unittest
from unittest.mock import patch

SOURCE = Path(os.environ.get('WAKE_NATIVE_MODULE', Path(__file__).parents[1] / 'wake_native.py'))
spec = importlib.util.spec_from_file_location('native_wake_identity_target', SOURCE)
assert spec is not None and spec.loader is not None
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)

SID = 'local-owner-session'


class Client:
    def __init__(self, snapshot=None, readback=None, failure=None):
        self.snapshot = snapshot if snapshot is not None else {'session_id': SID, 'stored_session_id': SID}
        self.readback = readback if readback is not None else {
            'admission_id': 'admission-1', 'ref': {'session_id': SID}, 'status': 'queued'}
        self.failure = failure
        self.calls = []

    async def rpc(self, method, **params):
        self.calls.append((method, params))
        if self.failure:
            raise self.failure
        return {'session.resume': self.snapshot,
                'prompt.submit': {'admission_id': 'admission-1', 'status': 'queued'},
                'prompt.receipt': self.readback}[method]


class AdmissionIdentity(unittest.TestCase):
    def send(self, client):
        @asynccontextmanager
        async def connect(endpoint):
            self.assertEqual(endpoint, 'discovered-endpoint')
            yield client
        with patch.object(native, 'discover', return_value='discovered-endpoint'), patch.object(native, '_connect', connect):
            return native.deliver(SID, 'workflow transition', 'stable-input-id', '/home')

    def test_exact_readback_accepts_and_retains_stable_input(self):
        client = Client()
        result = self.send(client)
        self.assertEqual(result['outcome'], 'delivered')
        self.assertEqual(result['admission_id'], 'admission-1')
        self.assertEqual([m for m, _ in client.calls], ['session.resume', 'prompt.submit', 'prompt.receipt'])
        submit = client.calls[1][1]
        self.assertEqual(submit['input_id'], 'stable-input-id')
        self.assertIs(submit['queued'], True)
        self.assertIs(submit['unattended'], False)

    def test_resume_cannot_switch_session(self):
        client = Client(snapshot={'session_id': 'other', 'stored_session_id': 'other'})
        self.assertEqual(self.send(client)['outcome'], 'refused')
        self.assertEqual([m for m, _ in client.calls], ['session.resume'])

    def test_resume_alias_cannot_switch_stored_identity(self):
        client = Client(snapshot={'session_id': SID, 'stored_session_id': 'other'})
        self.assertEqual(self.send(client)['outcome'], 'refused')
        self.assertEqual(len(client.calls), 1)

    def test_missing_stored_identity_is_not_invented(self):
        client = Client(snapshot={'session_id': SID})
        self.assertEqual(self.send(client)['outcome'], 'refused')
        self.assertEqual(len(client.calls), 1)

    def test_missing_resume_identity_is_not_acceptance(self):
        client = Client(snapshot={})
        self.assertEqual(self.send(client)['outcome'], 'refused')
        self.assertEqual(len(client.calls), 1)

    def test_receipt_must_name_returned_admission(self):
        client = Client(readback={'admission_id': 'other', 'ref': {'session_id': SID}, 'status': 'queued'})
        self.assertEqual(self.send(client)['outcome'], 'refused')

    def test_receipt_must_name_same_session(self):
        client = Client(readback={'admission_id': 'admission-1', 'ref': {'session_id': 'other'}, 'status': 'queued'})
        self.assertEqual(self.send(client)['outcome'], 'refused')

    def test_missing_readback_never_uses_submit_status(self):
        self.assertNotEqual(self.send(Client(readback={}))['outcome'], 'delivered')

    def test_missing_readback_status_is_retryable(self):
        client = Client(readback={'admission_id': 'admission-1', 'ref': {'session_id': SID}})
        self.assertEqual(self.send(client)['outcome'], 'retry')

    def test_unknown_readback_is_retryable(self):
        client = Client(readback={'admission_id': 'admission-1', 'ref': {'session_id': SID}, 'status': 'unknown'})
        self.assertEqual(self.send(client)['outcome'], 'retry')

    def test_missing_native_client_is_retryable_without_another_transport(self):
        package = types.ModuleType('hermes_cli')
        package.__path__ = []
        for module in [None, types.ModuleType('hermes_cli.gateway_client')]:
            with self.subTest(module_missing=module is None):
                with patch.dict(sys.modules, {'hermes_cli': package, 'hermes_cli.gateway_client': module}), patch.object(native, 'discover', return_value='discovered-endpoint'):
                    result = native.deliver(SID, 'wake', 'stable-input-id', '/home')
                self.assertEqual(result['outcome'], 'retry')
                self.assertEqual(result['reason'],
                                 'transport_error:ModuleNotFoundError' if module is None
                                 else 'transport_error:ImportError')

    def test_transport_error_does_not_retain_raw_secret(self):
        result = self.send(Client(failure=RuntimeError('Bearer private-credential-in-exception')))
        self.assertEqual(result['outcome'], 'retry')
        self.assertNotIn('private-credential', str(result))


class ReasonBoundary(unittest.TestCase):
    """zap review B1 on #749: the alnum <=80 shape is NOT the secret boundary —
    the SOURCE is. Only the two core typed exceptions (matched by class name,
    stdlib-safe duck) may mint a reason from str()/reason_code; a bare
    credential token on a generic exception must bucket to transport_error."""

    def send(self, client):
        @asynccontextmanager
        async def connect(endpoint):
            yield client
        with patch.object(native, 'discover', return_value='discovered-endpoint'), patch.object(native, '_connect', connect):
            return native.deliver(SID, 'workflow transition', 'stable-input-id', '/home')

    def test_bare_credential_token_is_not_a_reason(self):
        self.assertEqual(
            native._reason(RuntimeError('CanaryCredential_749_DoNotRetain')), '')

    def test_credential_shaped_failure_buckets_to_transport(self):
        for secret in ('CanaryCredential_749_DoNotRetain', 'ghp_749CanaryDoNotRetainXYZ'):
            with self.subTest(secret=secret):
                result = self.send(Client(failure=RuntimeError(secret)))
                self.assertEqual(result, {'outcome': 'retry', 'reason': 'transport_error:RuntimeError'})

    def test_rpc_error_type_still_yields_its_full_string_code(self):
        class GatewayRPCError(Exception):
            pass
        self.assertEqual(
            native._reason(GatewayRPCError('runtime_coordination_required')),
            'runtime_coordination_required')

    def test_unavailable_type_still_yields_its_reason_code(self):
        class GatewayUnavailableError(Exception):
            reason_code = 'inaccessible'
        self.assertEqual(
            native._reason(GatewayUnavailableError('no ready owner at dial time')),
            'inaccessible')

    def test_membership_head_branch_still_open_to_any_exception(self):
        self.assertEqual(native._reason(Exception('session_busy: mid-turn')),
                         'session_busy')

    # --- zap review B1 round 2 on #749: shape is NOT the allowlist ---
    # Core's rpc_error()/_bounded_reason bounds RECEIVED text by shape only,
    # so a GatewayRPCError can arrive whose str() is a PAT-shaped alnum token.
    # _reason must echo only codes the wake protocol NAMES; every other
    # bounded string is prose and buckets to transport_error, never echoed.

    @staticmethod
    def rpc_error(text):
        class GatewayRPCError(Exception):
            pass
        return GatewayRPCError(text)

    def test_rpc_error_shape_alone_does_not_mint_a_reason(self):
        for unlisted in ('CanaryCredential_749_DoNotRetain',
                         'ghp_749CanaryDeadBeef',
                         'request_faild'):  # near-miss of an allowlisted floor
            with self.subTest(unlisted=unlisted):
                self.assertEqual(native._reason(self.rpc_error(unlisted)), '')

    def test_rpc_error_unlisted_text_is_not_echoed_by_deliver(self):
        result = self.send(Client(failure=self.rpc_error('ghp_749CanaryDeadBeef')))
        self.assertEqual(result, {'outcome': 'retry', 'reason': 'transport_error:GatewayRPCError'})
        self.assertNotIn('749Canary', str(result))

    def test_rpc_error_allowlisted_codes_still_yield_their_names(self):
        for code in ('permission_denied', 'not_found', 'session_locked',
                     'session_busy', 'runtime_coordination_required',
                     'request_failed', 'unknown_method',
                     'unsupported_control'):
            with self.subTest(code=code):
                self.assertEqual(native._reason(self.rpc_error(code)), code)


class DiscoveryBoundary(unittest.TestCase):
    def discover(self, state, endpoint=None):
        package = types.ModuleType('hermes_cli')
        package.__path__ = []
        module = types.ModuleType('hermes_cli.gateway_runtime')
        setattr(module, 'discover_gateway_endpoint', lambda home, timeout: types.SimpleNamespace(state=state, endpoint=endpoint))
        with patch.dict(sys.modules, {'hermes_cli': package, 'hermes_cli.gateway_runtime': module}):
            return native.deliver(SID, 'wake', 'stable-input-id', '/home')

    def test_missing_native_discovery_preserves_optional_compatibility(self):
        package = types.ModuleType('hermes_cli')
        package.__path__ = []
        for module in [None, types.ModuleType('hermes_cli.gateway_runtime')]:
            with self.subTest(module_missing=module is None):
                with patch.dict(sys.modules, {'hermes_cli': package, 'hermes_cli.gateway_runtime': module}):
                    self.assertEqual(native.deliver(SID, 'wake', 'stable-input-id', '/home'), {'outcome': 'unavailable'})

    def test_absent_owner_allows_legacy_compatibility(self):
        self.assertEqual(self.discover('absent')['outcome'], 'unavailable')

    def test_authorization_refusal_cannot_use_legacy_transport(self):
        self.assertEqual(self.discover('inaccessible')['outcome'], 'refused')

    def test_draining_owner_remains_retryable_not_unavailable(self):
        self.assertEqual(self.discover('draining')['outcome'], 'retry')

    def test_ready_without_endpoint_cannot_start_an_owner(self):
        self.assertEqual(self.discover('ready')['outcome'], 'retry')


if __name__ == '__main__':
    unittest.main()
