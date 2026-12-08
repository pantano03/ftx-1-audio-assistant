"""Real signatures and hostile-archive regressions; no network/device needed."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from . import core


class Fixtures(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.private=self.root/'private.pem';self.public=self.root/'public.pem'
        self.openssl=shutil.which('openssl')
        subprocess.run([self.openssl,'genpkey','-algorithm','ED25519','-out',str(self.private)],check=True,capture_output=True)
        subprocess.run([self.openssl,'pkey','-in',str(self.private),'-pubout','-out',str(self.public)],check=True,capture_output=True)
        self.patch=patch.object(core,'OPENSSL',self.openssl);self.patch.start()
        self.files={'app.py':b'print("safe")\n','assistant_updates.py':b'pass\n','version.json':b'{"version":"1.0.1"}\n'}

    def tearDown(self):
        self.patch.stop();self.temp.cleanup()

    def release(self, members=None):
        payload=self.root/'ftx-assistant-1.0.1.tar.gz'
        with tarfile.open(payload,'w:gz') as out:
            for name,data in (members or self.files).items():
                info=tarfile.TarInfo(name);info.size=len(data)
                out.addfile(info,io.BytesIO(data))
        manifest=dict(schema=1,version='1.0.1',platform=core.PLATFORM,updater_protocol=1,
                      asset=payload.name,bytes=payload.stat().st_size,
                      sha256=hashlib.sha256(payload.read_bytes()).hexdigest(),
                      files={name:{'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()} for name,data in self.files.items()})
        path=self.root/'assistant-release.json';path.write_text(json.dumps(manifest))
        signature=self.root/'assistant-release.sig'
        subprocess.run([self.openssl,'pkeyutl','-sign','-inkey',str(self.private),'-rawin','-in',str(path),'-out',str(signature)],check=True,capture_output=True)
        return payload,manifest,path,signature


class ReleaseTests(Fixtures):
    def test_real_signature_payload_and_version(self):
        payload,manifest,path,signature=self.release()
        core.verify_signature(path,signature,self.public)
        core.validate_manifest(manifest)
        core.unpack(payload,manifest,self.root/'unpacked')
        self.assertEqual(core.read_version(self.root/'unpacked'),'1.0.1')

    def test_modified_manifest_and_wrong_key_are_rejected(self):
        payload,manifest,path,signature=self.release()
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaises(subprocess.CalledProcessError):core.verify_signature(path,signature,self.public)
        other=self.root/'other.pem';pub=self.root/'other-public.pem'
        subprocess.run([self.openssl,'genpkey','-algorithm','ED25519','-out',str(other)],check=True,capture_output=True)
        subprocess.run([self.openssl,'pkey','-in',str(other),'-pubout','-out',str(pub)],check=True,capture_output=True)
        with self.assertRaises(subprocess.CalledProcessError):core.verify_signature(path,signature,pub)

    def test_corrupt_payload_is_rejected_before_extracting(self):
        payload,manifest,*_=self.release();payload.write_bytes(payload.read_bytes()+b'bad')
        with self.assertRaises(ValueError):core.unpack(payload,manifest,self.root/'unpacked')
        self.assertFalse((self.root/'unpacked/app.py').exists())

    def test_traversal_credentials_and_runtime_paths_are_forbidden(self):
        _,manifest,*_=self.release()
        for name in ['../app.py','/etc/passwd','.speaker-volume','.ssh/authorized_keys','models/model.onnx','vendor/whisper-cli','licenses/../../x.txt']:
            test=json.loads(json.dumps(manifest));test['files'][name]={'bytes':1,'sha256':'a'*64}
            with self.subTest(name=name),self.assertRaises(ValueError):core.validate_manifest(test)

    def test_unlisted_archive_member_rejected(self):
        payload,manifest,*_=self.release(dict(self.files,**{'../escape.py':b'bad'}))
        with self.assertRaises(ValueError):core.unpack(payload,manifest,self.root/'unpacked')
        self.assertFalse((self.root/'escape.py').exists())

    def test_missing_or_duplicate_members_rejected(self):
        payload,manifest,*_=self.release({'app.py':self.files['app.py']})
        with self.assertRaises(ValueError):core.unpack(payload,manifest,self.root/'unpacked')

    def test_semver_is_numeric_and_strict(self):
        self.assertGreater(core.version('1.10.0'),core.version('1.9.9'))
        for value in ['../1','v1.0.0','1.0','1.0.0;sh','01.0.0']:
            with self.assertRaises(ValueError):core.version(value)

    def test_prepare_verifies_assets_then_offers_new_release(self):
        payload,manifest,path,signature=self.release()
        install=self.root/'installed';install.mkdir();(install/'version.json').write_text('{"version":"1.0.0"}')
        settings=dict(root=str(install),state=str(self.root/'state'),public_key=str(self.public),repository='owner/repo')
        base='https://github.com/owner/repo/releases/download/v1.0.1/'
        release={'tag_name':'v1.0.1','assets':[{'name':p.name,'browser_download_url':base+p.name} for p in [path,signature,payload]]}
        data={base+p.name:p.read_bytes() for p in [path,signature,payload]}
        data['https://api.github.com/repos/owner/repo/releases/latest']=json.dumps(release).encode()
        answer=core.prepare(settings,fetcher=lambda url,limit:data[url])
        self.assertEqual(answer['status'],'available')
        verified,folder=core.verified_cached(settings,answer['id'])
        self.assertEqual((folder/'app.py').read_bytes(),self.files['app.py'])
        self.assertEqual(verified['version'],'1.0.1')

    def test_manifest_cannot_redirect_to_other_repository(self):
        release={'tag_name':'v1.0.1','assets':[{'name':'assistant-release.json','browser_download_url':'https://evil.example/assistant-release.json'}]}
        settings=dict(root=str(self.root),state=str(self.root/'state'),repository='owner/repo')
        with self.assertRaises(ValueError):core.prepare(settings,fetcher=lambda url,limit:json.dumps(release).encode())


class WorkerTests(Fixtures):
    def setUp(self):
        super().setUp()
        from . import worker
        self.worker=worker
        payload,manifest,path,signature=self.release()
        self.identity=hashlib.sha256(path.read_bytes()).hexdigest()
        self.app=self.root/'application';self.app.mkdir()
        (self.app/'app.py').write_bytes(b'old application')
        (self.app/'version.json').write_text('{"version":"1.0.0"}')
        (self.app/'.radio-profiles.json').write_bytes(b'private radio state')
        self.settings=dict(root=str(self.app),state=str(self.root/'state'),public_key=str(self.public))
        folder=Path(self.settings['state'])/'downloads'/self.identity;folder.mkdir(parents=True)
        for item in [payload,path,signature]:shutil.copy2(item,folder/item.name)

    def test_good_update_commits_without_changing_radio_state(self):
        with patch.object(self.worker,'control'),patch.object(self.worker,'http'),patch.object(self.worker,'healthy',return_value=True):
            self.worker.install(self.settings,self.identity)
        self.assertEqual(core.read_version(self.app),'1.0.1')
        self.assertEqual((self.app/'.radio-profiles.json').read_bytes(),b'private radio state')
        state=Path(self.settings['state'])
        self.assertFalse((state/'transaction.json').exists())
        self.assertEqual(json.loads((state/'result.json').read_text())['outcome'],'installed')

    def test_failed_health_restores_previous_version(self):
        with (patch.object(self.worker,'control') as control,patch.object(self.worker,'http'),
              patch.object(self.worker,'healthy',return_value=False),
              patch.object(self.worker.time,'monotonic',side_effect=[0,100])):
            self.worker.install(self.settings,self.identity)
        self.assertEqual((self.app/'app.py').read_bytes(),b'old application')
        self.assertEqual(core.read_version(self.app),'1.0.0')
        self.assertFalse((self.app/'assistant_updates.py').exists())
        state=Path(self.settings['state'])
        self.assertEqual(json.loads((state/'result.json').read_text())['outcome'],'rolled_back')
        self.assertEqual(json.loads((state/'status.json').read_text())['status'],'rolled_back')
        calls=[call.args for call in control.call_args_list]
        self.assertLess(calls.index(('reset-failed',)),calls.index(('start','--no-block'),calls.index(('reset-failed',))))

    def test_missing_speakerphone_retains_recovery_journal(self):
        with patch.object(self.worker,'control'),patch.object(self.worker,'http'),patch.object(self.worker,'healthy',return_value=None):
            self.worker.install(self.settings,self.identity)
        state=Path(self.settings['state'])
        self.assertTrue((state/'transaction.json').exists())
        self.assertEqual(json.loads((state/'status.json').read_text())['status'],'waiting_for_speakerphone')
        with patch.object(self.worker,'control'),patch.object(self.worker,'http'),patch.object(self.worker,'healthy',return_value=True):
            self.worker.run(self.settings)
        self.assertFalse((state/'transaction.json').exists())

    def test_interrupted_copy_rolls_back_on_next_start(self):
        with patch.object(self.worker,'control'),patch.object(self.worker,'http'),patch.object(self.worker,'healthy',return_value=None):
            self.worker.install(self.settings,self.identity)
        state=Path(self.settings['state']);journal=json.loads((state/'transaction.json').read_text())
        journal['phase']='applying';core.save(state/'transaction.json',journal)
        with patch.object(self.worker,'control'):
            self.worker.run(self.settings)
        self.assertEqual(core.read_version(self.app),'1.0.0')
        self.assertEqual((self.app/'app.py').read_bytes(),b'old application')

    def test_corrupt_download_never_stops_application(self):
        folder=Path(self.settings['state'])/'downloads'/self.identity
        payload=folder/'ftx-assistant-1.0.1.tar.gz';payload.write_bytes(b'corrupt')
        with patch.object(self.worker,'control') as control,self.assertRaises(ValueError):
            self.worker.install(self.settings,self.identity)
        control.assert_not_called()
        self.assertEqual(core.read_version(self.app),'1.0.0')

    def test_recovery_journal_cannot_escape_application(self):
        journal=dict(id=self.identity,version='1.0.1',backup='/tmp/untrusted',phase='applying',originals={'../secret':True})
        with patch.object(self.worker,'control') as control,self.assertRaises(ValueError):
            self.worker.rollback(self.settings,journal)
        control.assert_not_called()


if __name__=='__main__':unittest.main()
