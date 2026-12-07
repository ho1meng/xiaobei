"""No live accounts or network. Retain fixtures inside the repository."""
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
import uuid
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('domestic', ROOT/'deploy/weilv/domestic.py')
D = importlib.util.module_from_spec(spec)
spec.loader.exec_module(D)


class FakeBrowser:
    def __init__(self, root):
        self.home = root/'browser'
        self.owner = 'owned-account'
        self.calls = []
        self.timeout_submit = False
        self.stale = False
        self.result = {'accepted': False}
        self.ledger = root/'state/ledger.json'

    @contextlib.contextmanager
    def lease(self):
        yield

    def open(self, url):
        self.calls.append(('open', url))

    def upload(self, selector, files):
        self.calls.append(('upload', selector))

    def call(self, action, params=None):
        self.calls.append((action, None))
        return {'ok': True}

    def dom(self, action, job=None):
        self.calls.append((action, None))
        if action == 'inspect':
            return {'status': 'ready', 'accountId': self.owner}
        if action == 'watch-upload':
            return {'selector': 'input[type=file]'}
        if action == 'verify':
            return {'ready': not self.stale, 'mediaSignature': 'media-1'}
        if action in {'upload-status', 'declare-ai'}:
            return {'ready': True}
        if action == 'submit':
            # The on-disk intent must already exist when a side effect dispatches.
            ledger = json.loads(self.ledger.read_text())
            saved = ledger['jobs'][job['platform']+':'+job['requestId']]
            assert saved['submissionAttempted'] and saved['state'] == 'submission_unknown'
            if self.timeout_submit:
                raise D.LocalError('OUTCOME_UNKNOWN')
            return {'clicked': True}
        if action == 'result':
            return self.result
        return {'ok': True}


class DomesticTests(unittest.TestCase):
    def setUp(self):
        self.root = ROOT/'test/weilv/_runs'/uuid.uuid4().hex
        self.root.mkdir(parents=True)
        self.workspace = self.root/'workspace'
        self.workspace.mkdir()
        self.media = self.workspace/'owned.png'
        self.media.write_bytes(b'owned fixture bytes')
        self.request_file = self.workspace/'request.json'
        self.raw = {'requestId': 'day-one', 'accountId': 'owned-account', 'kind': 'image',
                    'title': '采购规格核对', 'caption': '请通过平台私信说明采购需求。',
                    'media': ['owned.png'], 'declaration': 'ai'}
        self.request_file.write_text(json.dumps(self.raw))
        self.store = D.Store(self.root/'state')
        self.browser = FakeBrowser(self.root)
        self.transport = D.Transport(self.store, 'douyin', self.browser)
        self.request = D.plan(self.request_file, self.workspace, 'douyin')
        with self.store.lock():
            self.transport.bind(self.raw['accountId'])
        self.browser.calls.clear()

    def prepare(self):
        with self.store.lock():
            return self.transport.prepare(self.request)

    def publish(self):
        with self.store.lock():
            return self.transport.publish('day-one')

    def test_timeout_cannot_republish_or_create_duplicate_under_new_id(self):
        self.prepare()
        self.browser.timeout_submit = True
        result = self.publish()
        self.assertEqual(result['state'], 'submission_unknown')
        self.assertFalse(result['automaticVerification'])
        self.assertEqual(self.publish()['state'], 'submission_unknown')
        self.assertEqual(sum(c[0] == 'submit' for c in self.browser.calls), 1)
        with self.store.lock(), self.assertRaisesRegex(D.LocalError, 'DUPLICATE_CONTENT'):
            self.transport.prepare({**self.request, 'requestId': 'different-id'})
        with self.store.lock(), self.assertRaisesRegex(D.LocalError, 'CANNOT_BE_ABANDONED'):
            self.transport.close('day-one')

    def test_repeated_prepare_reuses_original_and_rejects_changed_content(self):
        self.prepare()
        self.assertTrue(self.prepare()['reused'])
        self.assertEqual(sum(c[0] == 'upload' for c in self.browser.calls), 1)
        with self.store.lock(), self.assertRaisesRegex(D.LocalError, 'CONTENT_MISMATCH'):
            self.transport.prepare({**self.request, 'fingerprint': 'different'})

    def test_account_switch_blocks_before_upload_or_click(self):
        self.browser.owner = 'different-account'
        with self.assertRaisesRegex(D.LocalError, 'ACCOUNT_MISMATCH'):
            self.prepare()
        self.assertFalse(any(c[0] == 'upload' for c in self.browser.calls))

    def test_media_change_after_preparation_cannot_submit(self):
        self.prepare()
        self.media.write_bytes(b'changed')
        with self.assertRaisesRegex(D.LocalError, 'MEDIA_CHANGED'):
            self.publish()
        self.assertFalse(any(c[0] == 'submit' for c in self.browser.calls))

    def test_changed_editor_cannot_submit(self):
        self.prepare()
        self.browser.stale = True
        with self.assertRaisesRegex(D.LocalError, 'DRAFT_CHANGED'):
            self.publish()
        self.assertFalse(self.store.load()['jobs']['douyin:day-one']['submissionAttempted'])

    def test_pending_job_blocks_other_contents_and_account_relogin(self):
        self.prepare()
        with self.store.lock(), self.assertRaisesRegex(D.LocalError, 'PUBLICATION_PENDING'):
            self.transport.prepare({**self.request, 'requestId': 'day-two', 'fingerprint': 'new-content'})
        with self.assertRaisesRegex(D.LocalError, 'PUBLICATION_PENDING'):
            self.transport.check(login=True)
        other = D.Transport(self.store, 'xiaohongshu', self.browser)
        with self.assertRaisesRegex(D.LocalError, 'PUBLICATION_PENDING'):
            other.check(login=True)

    def test_success_and_public_visibility_are_separate(self):
        self.prepare()
        self.publish()
        self.browser.result = {'accepted': True}
        self.assertEqual(self.transport.receipt('day-one')['state'], 'accepted_unresolved')
        self.browser.result = {'accepted': True, 'url': 'https://www.douyin.com/note/123456789?source=creator'}
        result = self.transport.receipt('day-one')
        self.assertEqual(result['url'], 'https://www.douyin.com/note/123456789')
        self.assertTrue(result['automaticVerification'])
        self.assertFalse(result['publicVisibilityVerified'])
        self.assertTrue(self.publish()['reused'])

    def test_receipt_without_submission_does_not_open_browser(self):
        self.prepare()
        self.browser.calls.clear()
        self.assertEqual(self.transport.receipt('day-one')['state'], 'prepared')
        self.assertFalse(self.browser.calls)

    def test_unfinished_legacy_receipt_blocks_new_transport(self):
        legacy = self.store.root.parent/'douyin-api/publication.json'
        D.write_json(legacy, {'state': 'submitted'})
        with self.assertRaisesRegex(D.LocalError, 'LEGACY_PUBLICATION'):
            self.prepare()
        self.assertFalse(self.browser.calls)

    def test_outside_and_symlink_media_and_private_content_are_rejected(self):
        for change, code in [({'media': ['../outside.png']}, 'MEDIA_OUTSIDE'),
                             ({'caption': '业务电话 18000000000'}, 'EXTERNAL_CONTACT'),
                             ({'caption': 'please email client@example.test'}, 'EXTERNAL_CONTACT'),
                             ({'kind': 'video'}, 'VIDEO_APPROVAL')]:
            self.request_file.write_text(json.dumps({**self.raw, **change}))
            with self.assertRaisesRegex(D.LocalError, code):
                D.plan(self.request_file, self.workspace, 'douyin')
        (self.workspace/'linked.png').symlink_to(self.media)
        self.request_file.write_text(json.dumps({**self.raw, 'media': ['linked.png']}))
        with self.assertRaisesRegex(D.LocalError, 'UNSAFE_STATE_PATH'):
            D.plan(self.request_file, self.workspace, 'douyin')

    def test_global_serial_lock_and_private_ledger(self):
        with self.store.lock(), self.assertRaisesRegex(D.LocalError, 'OPERATION_BUSY'):
            with D.Store(self.store.root).lock():
                pass
        self.assertEqual((self.store.root/'ledger.json').stat().st_mode & 0o777, 0o600)
        self.assertEqual(D.Store(self.store.root).load()['bindings']['douyin']['accountId'], 'owned-account')

    def test_official_urls_cannot_contain_credentials_or_unrelated_hosts(self):
        for value in ['https://www.douyin.com.evil.test/note/123',
                      'https://user:secret@www.douyin.com/note/123',
                      'https://www.xiaohongshu.com/explore/123', 'http://www.douyin.com/note/123']:
            with self.assertRaises(D.LocalError):
                D.valid_url('douyin', value)

    def test_selfhosted_wrappers_work_with_no_ofb_or_global_credentials(self):
        env = {'PATH': os.environ['PATH'], 'LANG': 'en_US.UTF-8', 'PYTHONDONTWRITEBYTECODE': '1',
               'XIAOBEI_VENDOR_SERVICES': 'disabled', 'XIAOBEI_DOMESTIC_TRANSPORT': 'selfhosted-browser',
               'XIAOBEI_DOMESTIC_STATE': str(self.store.root), 'XIAOBEI_BROWSER_HOME': str(self.root/'browser'),
               'XIAOBEI_DOMESTIC_WORKSPACE': str(self.workspace)}
        for path in ['expert-douyin/tools/douyin-publish/douyin-publish.sh',
                     'expert-xhs/tools/xhs-publish/xhs-publish.sh']:
            run = subprocess.run(['bash', str(ROOT/'crews/main/skills'/path), 'preview', '--request-file', str(self.request_file)],
                                 capture_output=True, text=True, env=env)
            self.assertEqual(run.returncode, 0, run.stderr + run.stdout)
            self.assertFalse(json.loads(run.stdout)['requiresRelay'])
        for path in ['expert-bd/tools/douyin-im/douyin-im.sh', 'expert-bd/tools/xhs-im/xhs-im.sh',
                     'douyin-hunter/douyin-hunter.sh', 'xhs-hunter/xhs-hunter.sh']:
            run = subprocess.run(['bash', str(ROOT/'crews/main/skills'/path), 'status'], capture_output=True, text=True, env=env)
            self.assertEqual(run.returncode, 2)
            self.assertEqual(json.loads(run.stdout)['error'], 'CAPABILITY_NOT_IMPLEMENTED_WITHOUT_VENDOR')

    def test_vendor_gate_precedes_key_loading_budget_and_network(self):
        sys.path.insert(0, str(ROOT/'crews/main/skills/_shared'))
        from xhs_utils import relay_transport
        with patch.dict(os.environ, {'XIAOBEI_VENDOR_SERVICES': 'disabled'}, clear=True), \
                patch.object(relay_transport, 'budget', side_effect=AssertionError('budget must not run')):
            with self.assertRaisesRegex(RuntimeError, 'VENDOR_SERVICES_DISABLED'):
                relay_transport.post('https://vendor.invalid', key='', request=lambda *_: self.fail('network called'))

    def test_campaign_request_uses_bound_owner_and_verified_domestic_images(self):
        post = {'title': '采购规格核对', 'body': '现有规格逐项确认。', 'cta': '通过平台咨询。',
                'hashtags': '#餐饮采购', 'assets': ['owned.png']}
        D.write_json(self.workspace/'operations/launch-content/domestic-reviewed.json',
                     {'reviewed': True, 'published': False, 'language': 'zh-CN',
                      'drafts': [{'product': 'escargots', 'douyin': post}]})
        D.write_json(self.workspace/'business_knowledge/assets/manifest.json',
                     [{'path': 'owned.png', 'domesticApproved': True,
                       'sha256': hashlib.sha256(self.media.read_bytes()).hexdigest()}])
        result = D.campaign_request(self.store, self.workspace, 'douyin', 'escargots', '2026-12-07')
        request = json.loads(Path(result['requestFile']).read_text())
        self.assertEqual(request['accountId'], 'owned-account')
        self.assertFalse(result['publishAttempted'])
        self.assertIn('通过平台咨询', request['caption'])
        self.media.write_bytes(b'different image')
        with self.assertRaisesRegex(D.LocalError, 'ASSET_CHECKSUM_MISMATCH'):
            D.campaign_request(self.store, self.workspace, 'douyin', 'escargots', '2026-12-07')

    def test_published_job_limits_next_submission_for_24_hours(self):
        self.prepare()
        self.publish()
        self.browser.result = {'accepted': True, 'url': 'https://www.douyin.com/note/123456789'}
        self.transport.receipt('day-one')
        second = {**self.request, 'requestId': 'day-two', 'fingerprint': 'fresh-new-content'}
        with self.store.lock():
            self.transport.prepare(second)
            with self.assertRaisesRegex(D.LocalError, 'ONE_SUBMISSION_PER_PLATFORM_PER_DAY'):
                self.transport.publish('day-two')
        self.assertEqual(sum(c[0] == 'submit' for c in self.browser.calls), 1)

    def test_manual_login_reserves_one_browser_and_finished_receipt_releases_it(self):
        ledger = self.store.load()
        ledger['browserSlot'] = 'xiaohongshu'
        self.store.save(ledger)
        with self.assertRaisesRegex(D.LocalError, 'OTHER_PLATFORM_BROWSER'):
            self.transport.check()
        self.assertFalse(self.browser.calls)
        ledger.pop('browserSlot')
        self.store.save(ledger)
        self.prepare()
        self.assertEqual(self.store.load()['browserSlot'], 'douyin')
        self.publish()
        self.browser.result = {'accepted': True, 'url': 'https://www.douyin.com/note/123456789'}
        self.transport.receipt('day-one')
        self.assertIsNone(self.store.load().get('browserSlot'))
        self.assertTrue(any(c[0] == 'stop' for c in self.browser.calls))


if __name__ == '__main__':
    unittest.main()
